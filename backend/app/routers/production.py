"""BOM-driven production execution, unit-converted consumption, packaging reconciliation, variance alerts & costing."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, Optional, Union

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import allow, get_user
from app.config import VARIANCE_TOLERANCE_PCT
from app.database import get_db
from app.finance import cash, convert_item_qty, normalize_unit, qty
from app.ledger import add_audit, add_movement, item_balance
from app.models import (
    BOMHeader, BOMLine, Cost, Item, Product, ProductionConsumption, Run, User,
)

router = APIRouter()


class ConsumptionEntry(BaseModel):
    quantity: Decimal = Field(ge=0)
    unit: Optional[str] = None


class ProductionRunInput(BaseModel):
    bom_id: int
    batches: int = Field(default=1, ge=1)
    good_packets: int = Field(gt=0)
    damaged_pouches: int = Field(default=0, ge=0)
    cartons_used: Optional[int] = Field(default=None, ge=0)
    labour: Decimal = Field(default=Decimal("0"), ge=0)
    utilities: Decimal = Field(default=Decimal("0"), ge=0)
    run_date: Optional[date] = None
    # Accepts either {item_id: qty} or {item_id: {"quantity": qty, "unit": "g"|"kg"|...}}
    actual_consumption: Dict[int, Union[Decimal, ConsumptionEntry]]


class CostInput(BaseModel):
    run_id: int
    labour: Decimal = Field(ge=0)
    utilities: Decimal = Field(ge=0)


def _compute_run_alerts(db: Session, run: Run, product_name: str) -> list[str]:
    alerts = []
    if abs(Decimal(str(run.yield_variance))) > VARIANCE_TOLERANCE_PCT:
        alerts.append(
            f"Run #{run.id} ({product_name}): yield variance {Decimal(str(run.yield_variance)):+.1f}%"
        )
    cons_rows = db.execute(
        select(ProductionConsumption, Item)
        .join(Item, Item.id == ProductionConsumption.item_id)
        .where(ProductionConsumption.run_id == run.id)
    ).all()
    for c, item in cons_rows:
        if abs(Decimal(str(c.variance_percent))) > VARIANCE_TOLERANCE_PCT:
            alerts.append(
                f"Run #{run.id} ({product_name}) {item.name}: consumption variance {Decimal(str(c.variance_percent)):+.1f}%"
            )
    return alerts


@router.post("/api/production/execute")
def execute_production(
    data: ProductionRunInput,
    db: Session = Depends(get_db),
    current: User = Depends(allow("production", "admin")),
):
    try:
        bom = db.query(BOMHeader).filter(BOMHeader.bom_id == data.bom_id).with_for_update().first()
        if bom is None:
            raise HTTPException(status_code=404, detail="BOM not found")
        product = db.query(Product).filter(Product.id == bom.product_id).with_for_update().first()
        if product is None:
            raise HTTPException(status_code=404, detail="Product for BOM not found")

        # Expected output MUST be derived strictly from the BOM.
        expected = bom.expected_output_packets * data.batches
        if data.good_packets + data.damaged_pouches <= 0:
            raise HTTPException(status_code=400, detail="Total produced quantity must be positive")
        if data.good_packets > expected:
            raise HTTPException(status_code=400, detail="Good output cannot exceed BOM expected output")

        lines = db.scalars(
            select(BOMLine).where(BOMLine.bom_id == bom.bom_id).order_by(BOMLine.item_id)
        ).all()
        if not lines:
            raise HTTPException(status_code=400, detail="BOM has no material lines")

        line_item_ids = {line.item_id for line in lines}
        supplied_ids = set(data.actual_consumption.keys())
        if line_item_ids != supplied_ids:
            missing = sorted(line_item_ids - supplied_ids)
            extra = sorted(supplied_ids - line_item_ids)
            raise HTTPException(
                status_code=422,
                detail={
                    "message": "actual_consumption must include exactly the BOM item IDs",
                    "missing_item_ids": missing,
                    "extra_item_ids": extra,
                },
            )

        # Lock consumed items AND the product's dedicated finished-goods item.
        locked_items: dict[int, Item] = {}
        for item_id in sorted(line_item_ids):
            item = db.query(Item).filter(Item.id == item_id).with_for_update().first()
            if item is None:
                raise HTTPException(status_code=404, detail=f"BOM item {item_id} not found")
            locked_items[item_id] = item

        finished_item = db.query(Item).filter(Item.id == product.finished_item_id).with_for_update().first()
        if finished_item is None:
            raise HTTPException(status_code=500, detail=f"Finished goods item missing for product '{product.name}'")

        scale = Decimal(str(data.batches))
        consumption = []
        pouch_consumed_total = None
        carton_consumed_total = None

        for line in lines:
            item = locked_items[line.item_id]
            planned_base = convert_item_qty(
                Decimal(str(line.quantity_per_batch)) * scale,
                line.unit,
                item,
            )

            raw_entry = data.actual_consumption[line.item_id]
            if isinstance(raw_entry, ConsumptionEntry):
                entered_val = raw_entry.quantity
                entered_unit = normalize_unit(raw_entry.unit or item.unit)
            else:
                entered_val = Decimal(str(raw_entry))
                entered_unit = item.unit

            if entered_val < 0:
                raise HTTPException(status_code=422, detail=f"Negative consumption is invalid for {item.name}")

            actual_base = convert_item_qty(entered_val, entered_unit, item)
            available = item_balance(db, item.id)
            if available < actual_base:
                raise HTTPException(
                    status_code=409,
                    detail=f"Insufficient {item.name}: available {available} {item.unit}; requested {actual_base}",
                )

            # Track packaging quantities for damaged pouch / carton reconciliation.
            if item.category == "packaging":
                lname = item.name.lower()
                if "carton" in lname or item.unit == "carton":
                    carton_consumed_total = actual_base
                elif "pouch" in lname or item.unit in ("piece", "packet"):
                    pouch_consumed_total = actual_base

            variance = qty(actual_base - planned_base)
            variance_percent = (
                Decimal("0.000")
                if planned_base == 0
                else (variance / planned_base * 100).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
            )
            unit_rate = Decimal(str(item.avg_rate or 0))
            mat_cost = cash(actual_base * unit_rate)
            consumption.append((line, item, planned_base, actual_base, variance, variance_percent, unit_rate, mat_cost))

        # Reconcile damaged pouches & packaging consumption
        if pouch_consumed_total is not None:
            expected_pouch_total = Decimal(data.good_packets + data.damaged_pouches)
            if pouch_consumed_total != expected_pouch_total:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Packaging reconciliation failed: pouch consumption ({pouch_consumed_total}) "
                        f"must equal good_packets ({data.good_packets}) + damaged_pouches ({data.damaged_pouches}) "
                        f"= {expected_pouch_total}"
                    ),
                )

        if data.cartons_used is not None and carton_consumed_total is not None:
            if Decimal(data.cartons_used) != carton_consumed_total:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Carton reconciliation failed: cartons_used ({data.cartons_used}) "
                        f"must match carton consumption ({carton_consumed_total})"
                    ),
                )

        effective_cartons = (
            data.cartons_used
            if data.cartons_used is not None
            else (int(carton_consumed_total) if carton_consumed_total is not None else 0)
        )

        yield_variance = (
            (Decimal(data.good_packets) - Decimal(expected)) / Decimal(expected) * 100
        ).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        oil_variance = next(
            (row[5] for row in consumption if "oil" in row[1].name.strip().lower()),
            Decimal("0.000"),
        )

        material_cost = cash(sum((row[7] for row in consumption), Decimal("0.00")))
        labour_cost = cash(data.labour)
        utilities_cost = cash(data.utilities)
        total_cost = cash(material_cost + labour_cost + utilities_cost)
        cost_per_packet = cash(total_cost / Decimal(data.good_packets))

        run = Run(
            bom_id=bom.bom_id,
            product_id=bom.product_id,
            expected=expected,
            actual=data.good_packets,
            damaged_pouches=data.damaged_pouches,
            cartons_used=effective_cartons,
            yield_variance=yield_variance,
            oil_variance=oil_variance,
            material_cost=material_cost,
            labour=labour_cost,
            utilities=utilities_cost,
            total_cost=total_cost,
            cost_per_packet=cost_per_packet,
            run_date=data.run_date or date.today(),
            created_by=current.id,
            created_at=datetime.utcnow(),
        )
        db.add(run)
        db.flush()

        for _, item, planned, actual, variance, variance_percent, unit_rate, mat_cost in consumption:
            db.add(
                ProductionConsumption(
                    run_id=run.id,
                    item_id=item.id,
                    planned_qty=planned,
                    actual_qty=actual,
                    unit=item.unit,
                    unit_rate=unit_rate,
                    material_cost=mat_cost,
                    variance_qty=variance,
                    variance_percent=variance_percent,
                )
            )
            note = f"Run #{run.id} ({product.name})"
            if item.category == "packaging" and "pouch" in item.name.lower() and data.damaged_pouches > 0:
                note += f" [good={data.good_packets}, damaged={data.damaged_pouches}]"
            add_movement(
                db,
                item.id,
                -actual,
                f"production-consumption:{run.id}",
                "production_run",
                run.id,
                notes=note,
                created_by=current.id,
            )

        if labour_cost > 0 or utilities_cost > 0:
            db.add(Cost(run_id=run.id, labour=labour_cost, utilities=utilities_cost))

        add_movement(
            db,
            finished_item.id,
            Decimal(data.good_packets),
            f"production-output:{run.id}",
            "production_run",
            run.id,
            notes=f"{data.good_packets} good packets of {product.name}",
            created_by=current.id,
        )
        add_audit(
            db,
            current.id,
            "production_run",
            run.id,
            "completed",
            f"Product={product.name}; good={data.good_packets}; damaged={data.damaged_pouches}; "
            f"cartons={effective_cartons}; material_cost={material_cost}; total_cost={total_cost}; cpp={cost_per_packet}",
        )
        db.commit()

        alerts = _compute_run_alerts(db, run, product.name)
        return {
            "run_id": run.id,
            "bom_id": bom.bom_id,
            "product_id": product.id,
            "product": product.name,
            "expected_output": expected,
            "good_output": data.good_packets,
            "damaged_pouches": data.damaged_pouches,
            "cartons_used": effective_cartons,
            "yield_variance_percent": float(yield_variance),
            "oil_variance_percent": float(oil_variance),
            "material_cost": float(material_cost),
            "labour": float(labour_cost),
            "utilities": float(utilities_cost),
            "total_cost": float(total_cost),
            "cost_per_packet": float(cost_per_packet),
            "alerts": alerts,
            "consumption": [
                {
                    "item_id": item.id,
                    "item": item.name,
                    "planned": float(planned),
                    "actual": float(actual),
                    "variance": float(variance),
                    "variance_percent": float(variance_percent),
                    "unit": item.unit,
                    "unit_rate": float(unit_rate),
                    "material_cost": float(mat_cost),
                    "flagged": abs(variance_percent) > VARIANCE_TOLERANCE_PCT,
                }
                for _, item, planned, actual, variance, variance_percent, unit_rate, mat_cost in consumption
            ],
            "finished_goods_balance": float(item_balance(db, finished_item.id)),
        }
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Production data conflict: {str(exc.orig)}")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Production transaction failed; all changes rolled back")


@router.post("/api/production/cost")
def record_cost(
    data: CostInput,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production")),
):
    run = db.query(Run).filter(Run.id == data.run_id).with_for_update().first()
    if run is None:
        raise HTTPException(status_code=404, detail="Production run not found")

    labour_cost = cash(data.labour)
    utilities_cost = cash(data.utilities)
    cost = Cost(run_id=run.id, labour=labour_cost, utilities=utilities_cost)
    db.add(cost)

    run.labour = labour_cost
    run.utilities = utilities_cost
    overhead = cash(labour_cost + utilities_cost)
    run.total_cost = cash(Decimal(str(run.material_cost)) + overhead)
    run.cost_per_packet = cash(run.total_cost / Decimal(run.actual)) if run.actual else Decimal("0.00")
    overhead_per_packet = cash(overhead / Decimal(run.actual)) if run.actual else Decimal("0.00")

    db.flush()
    add_audit(
        db,
        current.id,
        "production_cost",
        cost.id,
        "recorded",
        f"Run #{run.id}: materials={run.material_cost}; overhead={overhead}; "
        f"total_cost={run.total_cost}; cost_per_packet={run.cost_per_packet}",
    )
    db.commit()
    return {
        "cost_id": cost.id,
        "run_id": run.id,
        "material_cost": float(run.material_cost),
        "overheads": float(overhead),
        "total_cost": float(run.total_cost),
        "overhead_per_good_packet": float(overhead_per_packet),
        "cost_per_packet": float(run.cost_per_packet),
    }


@router.get("/api/production/history")
def production_history(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    rows = db.execute(
        select(Run, Product).join(Product, Product.id == Run.product_id).order_by(Run.id.desc())
    ).all()
    result = []
    for r, product in rows:
        cons_rows = db.execute(
            select(ProductionConsumption, Item)
            .join(Item, Item.id == ProductionConsumption.item_id)
            .where(ProductionConsumption.run_id == r.id)
            .order_by(ProductionConsumption.consumption_id)
        ).all()
        consumption = [
            {
                "item_id": item.id,
                "item": item.name,
                "planned": float(c.planned_qty),
                "actual": float(c.actual_qty),
                "unit": c.unit,
                "unit_rate": float(c.unit_rate),
                "material_cost": float(c.material_cost),
                "variance": float(c.variance_qty),
                "variance_percent": float(c.variance_percent),
                "flagged": abs(Decimal(str(c.variance_percent))) > VARIANCE_TOLERANCE_PCT,
            }
            for c, item in cons_rows
        ]
        result.append({
            "run_id": r.id,
            "bom_id": r.bom_id,
            "product_id": r.product_id,
            "product_name": product.name,
            "expected": r.expected,
            "actual": r.actual,
            "damaged_pouches": r.damaged_pouches,
            "cartons_used": r.cartons_used,
            "yield_variance_percent": float(r.yield_variance or 0),
            "oil_variance_percent": float(r.oil_variance or 0),
            "yield_flagged": abs(Decimal(str(r.yield_variance or 0))) > VARIANCE_TOLERANCE_PCT,
            "material_cost": float(r.material_cost),
            "labour": float(r.labour),
            "utilities": float(r.utilities),
            "total_cost": float(r.total_cost),
            "cost_per_packet": float(r.cost_per_packet),
            "margin_per_packet": float(cash(Decimal(str(product.price)) - Decimal(str(r.cost_per_packet)))),
            "run_date": r.run_date.isoformat() if r.run_date else None,
            "consumption": consumption,
        })
    return result


@router.get("/api/production/alerts")
def production_alerts(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    rows = db.execute(
        select(Run, Product).join(Product, Product.id == Run.product_id).order_by(Run.id.desc())
    ).all()
    alerts = []
    for r, product in rows:
        alerts.extend(_compute_run_alerts(db, r, product.name))
    return {"tolerance_percent": float(VARIANCE_TOLERANCE_PCT), "alerts": alerts}
