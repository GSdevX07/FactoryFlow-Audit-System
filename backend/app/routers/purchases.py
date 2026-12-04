"""Raw material & packaging purchases with unit conversion and weighted-average costing."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import allow, get_user
from app.database import get_db
from app.finance import cash, convert_item_qty, convert_item_rate, normalize_unit, weighted_avg_rate
from app.ledger import add_audit, add_movement, item_balance
from app.models import Item, Purchase, Supplier, User

router = APIRouter()


class PurchaseInput(BaseModel):
    supplier_id: int
    item_id: int
    quantity: Decimal = Field(gt=0)
    unit: Optional[str] = None
    unit_rate: Decimal = Field(gt=0)
    reference_no: str = Field(min_length=2, max_length=80)
    purchase_date: Optional[date] = None


@router.post("/api/purchases")
def create_purchase(
    data: PurchaseInput,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production")),
):
    try:
        supplier = db.get(Supplier, data.supplier_id)
        item = db.query(Item).filter(Item.id == data.item_id).with_for_update().first()
        if supplier is None:
            raise HTTPException(status_code=404, detail="Supplier not found")
        if item is None:
            raise HTTPException(status_code=404, detail="Inventory item not found")
        if item.category == "finished_goods":
            raise HTTPException(status_code=422, detail="Finished goods cannot be received via raw-material purchase")
        if db.scalar(select(Purchase).where(Purchase.reference_no == data.reference_no.strip())):
            raise HTTPException(status_code=409, detail="Purchase reference already exists")

        entered_unit = normalize_unit(data.unit or item.unit)
        qty_base = convert_item_qty(data.quantity, entered_unit, item)
        rate_base = convert_item_rate(data.unit_rate, entered_unit, item)
        line_total = cash(Decimal(str(data.quantity)) * Decimal(str(data.unit_rate)))

        old_qty = item_balance(db, item.id)
        new_avg = weighted_avg_rate(old_qty, item.avg_rate, qty_base, rate_base)
        item.avg_rate = new_avg

        p_date = data.purchase_date or date.today()
        purchase = Purchase(
            supplier_id=supplier.supplier_id,
            purchase_date=p_date,
            reference_no=data.reference_no.strip(),
            item_id=item.id,
            quantity=qty_base,
            unit=item.unit,
            unit_rate=rate_base,
            line_total=line_total,
            created_by=current.id,
            created_at=datetime.utcnow(),
        )
        db.add(purchase)
        db.flush()

        add_movement(
            db,
            item.id,
            qty_base,
            f"purchase:{purchase.purchase_id}",
            "purchase",
            purchase.purchase_id,
            notes=f"Ref {purchase.reference_no} ({data.quantity} {entered_unit} @ {data.unit_rate})",
            created_by=current.id,
        )
        add_audit(
            db,
            current.id,
            "purchase",
            purchase.purchase_id,
            "received",
            f"Received {qty_base} {item.unit} of {item.name} from {supplier.supplier_name}; "
            f"total={line_total}; new avg_rate={new_avg}/{item.unit}",
        )
        db.commit()
        return {
            "purchase_id": purchase.purchase_id,
            "reference_no": purchase.reference_no,
            "supplier": supplier.supplier_name,
            "item": item.name,
            "quantity_received": float(qty_base),
            "unit": item.unit,
            "unit_rate": float(rate_base),
            "line_total": float(purchase.line_total),
            "new_avg_rate": float(new_avg),
            "new_balance": float(item_balance(db, item.id)),
        }
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Purchase could not be saved: {str(exc.orig)}")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Purchase transaction failed")


@router.get("/api/purchases")
def get_purchases(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    rows = db.execute(
        select(Purchase, Supplier, Item, User)
        .join(Supplier, Supplier.supplier_id == Purchase.supplier_id)
        .join(Item, Item.id == Purchase.item_id)
        .outerjoin(User, User.id == Purchase.created_by)
        .order_by(Purchase.purchase_id.desc())
    ).all()
    return [
        {
            "purchase_id": p.purchase_id,
            "reference_no": p.reference_no,
            "supplier_id": s.supplier_id,
            "supplier": s.supplier_name,
            "item_id": i.id,
            "item": i.name,
            "quantity": float(p.quantity),
            "unit": p.unit,
            "unit_rate": float(p.unit_rate),
            "line_total": float(p.line_total),
            "purchase_date": p.purchase_date.isoformat(),
            "recorded_by": (u.full_name or u.username) if u else "—",
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p, s, i, u in rows
    ]
