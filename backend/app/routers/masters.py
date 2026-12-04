"""Master data CRUD (customers, suppliers, products, items, BOMs, GST rates) and stock ledger reads."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import allow, get_user
from app.database import get_db
from app.finance import cash, normalize_unit, qty, rate4
from app.ledger import add_audit, add_movement, item_balance
from app.models import (
    BOMHeader, BOMLine, Customer, GSTRate, Item, Movement, Product, Supplier, User,
)

router = APIRouter()


# -----------------------------------------------------------------------------
# SCHEMAS
# -----------------------------------------------------------------------------
class CustomerInput(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    customer_type: str = Field(default="Retailer", max_length=40)
    state: str = Field(min_length=2, max_length=80)
    gstin: Optional[str] = Field(default="", max_length=20)
    address: Optional[str] = Field(default="", max_length=255)
    phone: Optional[str] = Field(default="", max_length=30)


class SupplierInput(BaseModel):
    supplier_name: str = Field(min_length=1, max_length=160)
    state: str = Field(min_length=2, max_length=80)
    gstin: Optional[str] = Field(default="", max_length=20)
    phone: Optional[str] = Field(default="", max_length=30)


class ProductInput(BaseModel):
    sku: Optional[str] = Field(default=None, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    pack_size: str = Field(default="200g", max_length=40)
    packets_per_carton: int = Field(default=20, ge=1)
    price: Decimal = Field(gt=0)
    gst: Decimal = Field(ge=0, le=28, default=Decimal("5.00"))
    hsn: Optional[str] = Field(default="1905", max_length=20)
    opening_stock: Decimal = Field(ge=0, default=Decimal("0"))


class ItemInput(BaseModel):
    sku: Optional[str] = Field(default=None, max_length=40)
    name: str = Field(min_length=1, max_length=160)
    category: str = Field(pattern="^(raw_material|packaging|finished_goods)$")
    unit: str = Field(min_length=1, max_length=20)
    avg_rate: Decimal = Field(ge=0, default=Decimal("0"))
    packets_per_carton: int = Field(default=20, ge=1)
    opening_stock: Decimal = Field(ge=0, default=Decimal("0"))


class BOMLineInput(BaseModel):
    item_id: int
    quantity_per_batch: Decimal = Field(gt=0)
    unit: Optional[str] = None


class BOMInput(BaseModel):
    product_id: int
    batch_size_packets: int = Field(default=1, ge=1)
    expected_output_packets: int = Field(gt=0)
    materials: List[BOMLineInput] = Field(min_length=1)


class GSTRateInput(BaseModel):
    description: str = Field(min_length=1, max_length=160)
    rate_percent: Decimal = Field(ge=0, le=28)
    effective_from: date


# -----------------------------------------------------------------------------
# CUSTOMERS
# -----------------------------------------------------------------------------
@router.get("/api/customers")
def list_customers(
    db: Session = Depends(get_db),
    current: User = Depends(allow("salesman", "admin", "auditor", "owner")),
):
    rows = db.scalars(select(Customer).order_by(Customer.id)).all()
    if current.role == "salesman":
        return [
            {
                "id": c.id,
                "name": c.name,
                "customer_type": c.customer_type,
                "state": c.state,
            }
            for c in rows
        ]
    return [
        {
            "id": c.id,
            "name": c.name,
            "customer_type": c.customer_type,
            "state": c.state,
            "gstin": c.gstin or "",
            "address": c.address or "",
            "phone": c.phone or "",
        }
        for c in rows
    ]


@router.post("/api/customers")
def create_customer(data: CustomerInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    c = Customer(
        name=data.name.strip(),
        customer_type=data.customer_type.strip(),
        state=data.state.strip(),
        gstin=(data.gstin or "").strip(),
        address=(data.address or "").strip(),
        phone=(data.phone or "").strip(),
    )
    db.add(c)
    db.flush()
    add_audit(db, current.id, "customer", c.id, "created", f"Customer {c.name} ({c.state})")
    db.commit()
    return {"id": c.id, "name": c.name, "customer_type": c.customer_type, "state": c.state, "gstin": c.gstin}


@router.put("/api/customers/{customer_id}")
def update_customer(customer_id: int, data: CustomerInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    c = db.get(Customer, customer_id)
    if not c:
        raise HTTPException(status_code=404, detail="Customer not found")
    c.name = data.name.strip()
    c.customer_type = data.customer_type.strip()
    c.state = data.state.strip()
    c.gstin = (data.gstin or "").strip()
    c.address = (data.address or "").strip()
    c.phone = (data.phone or "").strip()
    add_audit(db, current.id, "customer", c.id, "updated", f"Updated customer {c.name} ({c.state})")
    db.commit()
    return {"id": c.id, "name": c.name, "customer_type": c.customer_type, "state": c.state, "gstin": c.gstin}


# -----------------------------------------------------------------------------
# SUPPLIERS
# -----------------------------------------------------------------------------
@router.get("/api/suppliers")
def list_suppliers(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    rows = db.scalars(select(Supplier).order_by(Supplier.supplier_id)).all()
    return [
        {
            "supplier_id": s.supplier_id,
            "supplier_name": s.supplier_name,
            "state": s.state,
            "gstin": s.gstin or "",
            "phone": s.phone or "",
        }
        for s in rows
    ]


@router.post("/api/suppliers")
def create_supplier(data: SupplierInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    s = Supplier(
        supplier_name=data.supplier_name.strip(),
        state=data.state.strip(),
        gstin=(data.gstin or "").strip(),
        phone=(data.phone or "").strip(),
    )
    db.add(s)
    db.flush()
    add_audit(db, current.id, "supplier", s.supplier_id, "created", f"Supplier {s.supplier_name} ({s.state})")
    db.commit()
    return {"supplier_id": s.supplier_id, "supplier_name": s.supplier_name, "state": s.state, "gstin": s.gstin}


@router.put("/api/suppliers/{supplier_id}")
def update_supplier(supplier_id: int, data: SupplierInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    s = db.get(Supplier, supplier_id)
    if not s:
        raise HTTPException(status_code=404, detail="Supplier not found")
    s.supplier_name = data.supplier_name.strip()
    s.state = data.state.strip()
    s.gstin = (data.gstin or "").strip()
    s.phone = (data.phone or "").strip()
    add_audit(db, current.id, "supplier", s.supplier_id, "updated", f"Updated supplier {s.supplier_name}")
    db.commit()
    return {"supplier_id": s.supplier_id, "supplier_name": s.supplier_name, "state": s.state, "gstin": s.gstin}


# -----------------------------------------------------------------------------
# PRODUCTS (each product has its own dedicated finished_goods Item!)
# -----------------------------------------------------------------------------
@router.get("/api/products")
def list_products(
    db: Session = Depends(get_db),
    current: User = Depends(allow("salesman", "admin", "production", "auditor", "owner")),
):
    rows = db.scalars(select(Product).order_by(Product.id)).all()
    return [
        {
            "id": p.id,
            "sku": p.sku or f"PROD-{p.id}",
            "name": p.name,
            "pack_size": p.pack_size,
            "packets_per_carton": p.packets_per_carton,
            "price": float(p.price),
            "gst": float(p.gst),
            "hsn": p.hsn or "1905",
            "finished_item_id": p.finished_item_id,
            "finished_stock": float(item_balance(db, p.finished_item_id)),
        }
        for p in rows
    ]


@router.post("/api/products")
def create_product(data: ProductInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    try:
        fg_name = f"{data.name.strip()} finished goods"
        fg_sku = f"FG-{data.sku.strip()}" if data.sku else None
        fg_item = Item(
            sku=fg_sku,
            name=fg_name,
            category="finished_goods",
            unit="packet",
            avg_rate=Decimal("0.0000"),
            packets_per_carton=data.packets_per_carton,
        )
        db.add(fg_item)
        db.flush()
        if data.opening_stock > 0:
            add_movement(
                db, fg_item.id, qty(data.opening_stock),
                "opening_stock", "opening", None,
                notes=f"Opening FG stock for {data.name}", created_by=current.id,
            )
        p = Product(
            sku=data.sku.strip() if data.sku else None,
            name=data.name.strip(),
            pack_size=data.pack_size.strip(),
            packets_per_carton=data.packets_per_carton,
            price=cash(data.price),
            gst=cash(data.gst),
            hsn=(data.hsn or "1905").strip(),
            finished_item_id=fg_item.id,
        )
        db.add(p)
        db.flush()
        add_audit(db, current.id, "product", p.id, "created", f"Created product {p.name} ({p.pack_size}) @ {p.price}")
        db.commit()
        return {
            "id": p.id,
            "sku": p.sku,
            "name": p.name,
            "pack_size": p.pack_size,
            "price": float(p.price),
            "gst": float(p.gst),
            "hsn": p.hsn,
            "finished_item_id": p.finished_item_id,
            "finished_stock": float(item_balance(db, p.finished_item_id)),
        }
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Product conflict: {str(exc.orig)}")


@router.put("/api/products/{product_id}")
def update_product(product_id: int, data: ProductInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    p = db.get(Product, product_id)
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    p.sku = data.sku.strip() if data.sku else p.sku
    p.name = data.name.strip()
    p.pack_size = data.pack_size.strip()
    p.packets_per_carton = data.packets_per_carton
    p.price = cash(data.price)
    p.gst = cash(data.gst)
    p.hsn = (data.hsn or "1905").strip()
    fg_item = db.get(Item, p.finished_item_id)
    if fg_item:
        fg_item.name = f"{p.name} finished goods"
        fg_item.packets_per_carton = p.packets_per_carton
    add_audit(db, current.id, "product", p.id, "updated", f"Updated product {p.name} price={p.price} gst={p.gst}%")
    db.commit()
    return {
        "id": p.id, "sku": p.sku, "name": p.name, "pack_size": p.pack_size,
        "price": float(p.price), "gst": float(p.gst), "hsn": p.hsn,
        "finished_item_id": p.finished_item_id,
    }


# -----------------------------------------------------------------------------
# ITEMS & INVENTORY LEDGER
# -----------------------------------------------------------------------------
@router.get("/api/items")
def list_items(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    rows = db.scalars(select(Item).order_by(Item.id)).all()
    return [
        {
            "id": item.id,
            "sku": item.sku or f"ITEM-{item.id}",
            "name": item.name,
            "category": item.category,
            "unit": item.unit,
            "avg_rate": float(item.avg_rate),
            "packets_per_carton": item.packets_per_carton,
            "balance": float(item_balance(db, item.id)),
        }
        for item in rows
    ]


@router.post("/api/items")
def create_item(data: ItemInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    try:
        norm_unit = normalize_unit(data.unit)
        item = Item(
            sku=data.sku.strip() if data.sku else None,
            name=data.name.strip(),
            category=data.category,
            unit=norm_unit,
            avg_rate=rate4(data.avg_rate),
            packets_per_carton=data.packets_per_carton,
        )
        db.add(item)
        db.flush()
        if data.opening_stock > 0:
            add_movement(
                db, item.id, qty(data.opening_stock),
                "opening_stock", "opening", None,
                notes=f"Opening stock for {item.name}", created_by=current.id,
            )
        add_audit(db, current.id, "item", item.id, "created", f"Created item {item.name} ({item.unit}) avg_rate={item.avg_rate}")
        db.commit()
        return {
            "id": item.id, "sku": item.sku, "name": item.name,
            "category": item.category, "unit": item.unit,
            "avg_rate": float(item.avg_rate), "balance": float(item_balance(db, item.id)),
        }
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Item conflict: {str(exc.orig)}")


@router.put("/api/items/{item_id}")
def update_item(item_id: int, data: ItemInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    item = db.get(Item, item_id)
    if not item:
        raise HTTPException(status_code=404, detail="Item not found")
    item.sku = data.sku.strip() if data.sku else item.sku
    item.name = data.name.strip()
    item.category = data.category
    item.unit = normalize_unit(data.unit)
    item.avg_rate = rate4(data.avg_rate)
    item.packets_per_carton = data.packets_per_carton
    add_audit(db, current.id, "item", item.id, "updated", f"Updated item {item.name} ({item.unit})")
    db.commit()
    return {
        "id": item.id, "sku": item.sku, "name": item.name,
        "category": item.category, "unit": item.unit, "avg_rate": float(item.avg_rate),
    }


@router.get("/api/inventory")
def inventory(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    result = []
    for item in db.scalars(select(Item).order_by(Item.id)):
        bal = item_balance(db, item.id)
        entry = {
            "item_id": item.id,
            "sku": item.sku or f"ITEM-{item.id}",
            "name": item.name,
            "category": item.category,
            "unit": item.unit,
            "balance": float(bal),
        }
        if current.role != "production":
            entry["avg_rate"] = float(item.avg_rate)
            entry["stock_value"] = float(cash(bal * Decimal(str(item.avg_rate))))
        result.append(entry)
    return result


@router.get("/api/inventory/ledger")
def inventory_ledger(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    rows = db.execute(
        select(Movement, Item).join(Item, Item.id == Movement.item_id).order_by(Movement.id.desc()).limit(500)
    ).all()
    return [
        {
            "movement_id": movement.id,
            "item_id": item.id,
            "item": item.name,
            "category": item.category,
            "unit": item.unit,
            "delta": float(movement.delta),
            "source": movement.source,
            "reference_type": movement.reference_type,
            "reference_id": movement.reference_id,
            "notes": movement.notes,
            "created_at": movement.created_at.isoformat() if movement.created_at else None,
        }
        for movement, item in rows
    ]


# -----------------------------------------------------------------------------
# BOM MANAGEMENT
# -----------------------------------------------------------------------------
@router.get("/api/bom")
def list_boms(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    output = []
    for bom in db.scalars(select(BOMHeader).order_by(BOMHeader.bom_id)):
        lines = db.scalars(
            select(BOMLine).where(BOMLine.bom_id == bom.bom_id).order_by(BOMLine.bom_line_id)
        ).all()
        materials = []
        for line in lines:
            it = db.get(Item, line.item_id)
            materials.append({
                "item_id": line.item_id,
                "item_name": line.item_name,
                "category": it.category if it else "raw_material",
                "quantity_per_batch": float(line.quantity_per_batch),
                "unit": line.unit,
                "base_unit": it.unit if it else line.unit,
                "avg_rate": float(it.avg_rate) if it else 0.0,
                "available_balance": float(item_balance(db, line.item_id)),
            })
        output.append({
            "bom_id": bom.bom_id,
            "product_id": bom.product_id,
            "product_name": bom.product_name,
            "batch_size_packets": bom.batch_size_packets,
            "expected_output_packets": bom.expected_output_packets,
            "materials": materials,
        })
    return output


@router.post("/api/bom")
def create_bom(data: BOMInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    product = db.get(Product, data.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    bom = BOMHeader(
        product_id=product.id,
        product_name=product.name,
        batch_size_packets=data.batch_size_packets,
        expected_output_packets=data.expected_output_packets,
        created_at=datetime.utcnow(),
    )
    db.add(bom)
    db.flush()
    seen_items = set()
    for line in data.materials:
        if line.item_id in seen_items:
            raise HTTPException(status_code=422, detail=f"Duplicate item {line.item_id} in BOM")
        seen_items.add(line.item_id)
        item = db.get(Item, line.item_id)
        if not item:
            raise HTTPException(status_code=404, detail=f"Item {line.item_id} not found")
        line_unit = normalize_unit(line.unit or item.unit)
        db.add(BOMLine(
            bom_id=bom.bom_id,
            item_id=item.id,
            item_name=item.name,
            quantity_per_batch=qty(line.quantity_per_batch),
            unit=line_unit,
        ))
    add_audit(db, current.id, "bom", bom.bom_id, "created", f"BOM for {product.name}, expected={bom.expected_output_packets}")
    db.commit()
    return {"bom_id": bom.bom_id, "product_id": bom.product_id, "expected_output_packets": bom.expected_output_packets}


@router.put("/api/bom/{bom_id}")
def update_bom(bom_id: int, data: BOMInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    bom = db.get(BOMHeader, bom_id)
    if not bom:
        raise HTTPException(status_code=404, detail="BOM not found")
    product = db.get(Product, data.product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    bom.product_id = product.id
    bom.product_name = product.name
    bom.batch_size_packets = data.batch_size_packets
    bom.expected_output_packets = data.expected_output_packets

    existing_lines = db.scalars(select(BOMLine).where(BOMLine.bom_id == bom.bom_id)).all()
    for el in existing_lines:
        db.delete(el)
    db.flush()

    seen_items = set()
    for line in data.materials:
        if line.item_id in seen_items:
            raise HTTPException(status_code=422, detail=f"Duplicate item {line.item_id} in BOM")
        seen_items.add(line.item_id)
        item = db.get(Item, line.item_id)
        if not item:
            raise HTTPException(status_code=404, detail=f"Item {line.item_id} not found")
        db.add(BOMLine(
            bom_id=bom.bom_id,
            item_id=item.id,
            item_name=item.name,
            quantity_per_batch=qty(line.quantity_per_batch),
            unit=normalize_unit(line.unit or item.unit),
        ))
    add_audit(db, current.id, "bom", bom.bom_id, "updated", f"Updated BOM #{bom.bom_id} for {product.name}")
    db.commit()
    return {"bom_id": bom.bom_id, "product_id": bom.product_id, "expected_output_packets": bom.expected_output_packets}


# -----------------------------------------------------------------------------
# GST RATES
# -----------------------------------------------------------------------------
@router.get("/api/gst-rates")
def list_gst_rates(
    db: Session = Depends(get_db),
    current: User = Depends(allow("salesman", "admin", "auditor", "owner")),
):
    rows = db.scalars(select(GSTRate).order_by(GSTRate.gst_rate_id)).all()
    return [
        {
            "gst_rate_id": g.gst_rate_id,
            "description": g.description,
            "rate_percent": float(g.rate_percent),
            "effective_from": g.effective_from.isoformat(),
        }
        for g in rows
    ]


@router.post("/api/gst-rates")
def create_gst_rate(data: GSTRateInput, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    g = GSTRate(description=data.description.strip(), rate_percent=cash(data.rate_percent), effective_from=data.effective_from)
    db.add(g)
    db.flush()
    add_audit(db, current.id, "gst_rate", g.gst_rate_id, "created", f"GST rate {g.description} @ {g.rate_percent}%")
    db.commit()
    return {"gst_rate_id": g.gst_rate_id, "description": g.description, "rate_percent": float(g.rate_percent)}
