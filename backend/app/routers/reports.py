"""Monthly reports, customer-wise receivables ageing, Owner dashboard, audit log, CSV & Excel exports."""
from __future__ import annotations

import csv
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from openpyxl import Workbook
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import allow, get_user
from app.config import VARIANCE_TOLERANCE_PCT
from app.database import get_db
from app.finance import cash, qty
from app.ledger import item_balance
from app.models import (
    AuditLog, Customer, Invoice, Item, Movement, Order, Product,
    ProductionConsumption, Purchase, Run, Supplier, User,
)

router = APIRouter()


def _ageing_bucket(days: int) -> str:
    if days <= 30:
        return "0-30 days"
    if days <= 60:
        return "31-60 days"
    return "60+ days"


def _build_receivables_ageing(db: Session):
    rows = db.execute(
        select(Invoice, Order, Customer)
        .join(Order, Invoice.order_id == Order.id)
        .join(Customer, Order.customer_id == Customer.id)
        .where(Invoice.status == "posted")
        .order_by(Invoice.id.desc())
    ).all()

    today = date.today()
    invoice_list = []
    cust_map = {}

    for inv, order, cust in rows:
        total = cash(inv.total)
        paid = cash(inv.paid)
        outstanding = cash(total - paid)
        days = max(0, (today - inv.invoice_date).days)
        bucket = _ageing_bucket(days)

        invoice_list.append({
            "invoice_id": inv.id,
            "invoice_no": inv.invoice_no,
            "invoice_date": inv.invoice_date.isoformat(),
            "order_id": order.id,
            "customer_id": cust.id,
            "customer": cust.name,
            "customer_state": cust.state,
            "total": float(total),
            "paid": float(paid),
            "outstanding": float(outstanding),
            "days": days,
            "bucket": bucket,
            "dispatched": inv.dispatched,
        })

        if cust.id not in cust_map:
            cust_map[cust.id] = {
                "customer_id": cust.id,
                "customer_name": cust.name,
                "state": cust.state,
                "total_invoiced": Decimal("0.00"),
                "total_paid": Decimal("0.00"),
                "bucket_0_30": Decimal("0.00"),
                "bucket_31_60": Decimal("0.00"),
                "bucket_60_plus": Decimal("0.00"),
                "total_outstanding": Decimal("0.00"),
            }
        entry = cust_map[cust.id]
        entry["total_invoiced"] += total
        entry["total_paid"] += paid
        entry["total_outstanding"] += outstanding
        if outstanding > 0:
            if days <= 30:
                entry["bucket_0_30"] += outstanding
            elif days <= 60:
                entry["bucket_31_60"] += outstanding
            else:
                entry["bucket_60_plus"] += outstanding

    by_customer = [
        {
            "customer_id": v["customer_id"],
            "customer_name": v["customer_name"],
            "state": v["state"],
            "total_invoiced": float(cash(v["total_invoiced"])),
            "total_paid": float(cash(v["total_paid"])),
            "bucket_0_30": float(cash(v["bucket_0_30"])),
            "bucket_31_60": float(cash(v["bucket_31_60"])),
            "bucket_60_plus": float(cash(v["bucket_60_plus"])),
            "total_outstanding": float(cash(v["total_outstanding"])),
        }
        for v in cust_map.values()
    ]
    return invoice_list, by_customer


def _parse_month(month: Optional[str]) -> tuple[str, date, date]:
    if not month:
        today = date.today()
        month = today.strftime("%Y-%m")
    try:
        year_s, mon_s = month.split("-")
        year_i, mon_i = int(year_s), int(mon_s)
        start = date(year_i, mon_i, 1)
        if mon_i == 12:
            end = date(year_i + 1, 1, 1)
        else:
            end = date(year_i, mon_i + 1, 1)
        return month, start, end
    except Exception:
        raise HTTPException(status_code=422, detail="Invalid month format; expected YYYY-MM")


def _build_monthly_data(db: Session, month: Optional[str]):
    month_str, start_d, end_d = _parse_month(month)

    # 1. Sales & GST for the month
    inv_rows = db.execute(
        select(Invoice, Order, Customer, Product)
        .join(Order, Order.id == Invoice.order_id)
        .join(Customer, Customer.id == Order.customer_id)
        .join(Product, Product.id == Order.product_id)
        .where(Invoice.status == "posted", Invoice.invoice_date >= start_d, Invoice.invoice_date < end_d)
        .order_by(Invoice.invoice_date, Invoice.id)
    ).all()

    sales_rows = []
    gst_taxable = gst_cgst = gst_sgst = gst_igst = gst_total = Decimal("0.00")
    for inv, o, c, p in inv_rows:
        gst_taxable += Decimal(str(inv.taxable))
        gst_cgst += Decimal(str(inv.cgst))
        gst_sgst += Decimal(str(inv.sgst))
        gst_igst += Decimal(str(inv.igst))
        gst_total += Decimal(str(inv.total))
        sales_rows.append({
            "invoice_id": inv.id,
            "invoice_no": inv.invoice_no,
            "invoice_date": inv.invoice_date.isoformat(),
            "customer": c.name,
            "state": c.state,
            "product": p.name,
            "qty": o.qty,
            "taxable": float(inv.taxable),
            "cgst": float(inv.cgst),
            "sgst": float(inv.sgst),
            "igst": float(inv.igst),
            "total": float(inv.total),
            "paid": float(inv.paid),
            "dispatched": inv.dispatched,
        })

    gst_summary = {
        "taxable": float(cash(gst_taxable)),
        "cgst": float(cash(gst_cgst)),
        "sgst": float(cash(gst_sgst)),
        "igst": float(cash(gst_igst)),
        "total": float(cash(gst_total)),
        "invoice_count": len(sales_rows),
    }

    # 2. Purchases for the month
    pur_rows = db.execute(
        select(Purchase, Supplier, Item)
        .join(Supplier, Supplier.supplier_id == Purchase.supplier_id)
        .join(Item, Item.id == Purchase.item_id)
        .where(Purchase.purchase_date >= start_d, Purchase.purchase_date < end_d)
        .order_by(Purchase.purchase_date, Purchase.purchase_id)
    ).all()
    purchase_list = []
    purchase_total = Decimal("0.00")
    for p, s, i in pur_rows:
        purchase_total += Decimal(str(p.line_total))
        purchase_list.append({
            "purchase_id": p.purchase_id,
            "reference_no": p.reference_no,
            "purchase_date": p.purchase_date.isoformat(),
            "supplier": s.supplier_name,
            "item": i.name,
            "quantity": float(p.quantity),
            "unit": p.unit,
            "unit_rate": float(p.unit_rate),
            "line_total": float(p.line_total),
        })

    # 3. Stock summary (opening, receipts, issues, closing)
    movements_all = db.scalars(select(Movement).order_by(Movement.id)).all()
    stock_rows = []
    for item in db.scalars(select(Item).order_by(Item.id)).all():
        item_mvs = [m for m in movements_all if m.item_id == item.id]
        opening = Decimal("0.000")
        receipts = Decimal("0.000")
        issues = Decimal("0.000")
        for m in item_mvs:
            d = Decimal(str(m.delta))
            if m.reference_type == "opening" or (m.source or "").lower().endswith("opening stock") or m.source == "opening_stock":
                opening += d
            elif d > 0:
                receipts += d
            else:
                issues += abs(d)
        closing = qty(opening + receipts - issues)
        stock_rows.append({
            "item_id": item.id,
            "name": item.name,
            "category": item.category,
            "unit": item.unit,
            "opening": float(qty(opening)),
            "receipts": float(qty(receipts)),
            "issues": float(qty(issues)),
            "closing": float(closing),
            "avg_rate": float(item.avg_rate),
            "closing_value": float(cash(closing * Decimal(str(item.avg_rate)))),
        })

    # 4. Production runs for the month + variance alerts
    run_rows = db.execute(
        select(Run, Product)
        .join(Product, Product.id == Run.product_id)
        .where(Run.run_date >= start_d, Run.run_date < end_d)
        .order_by(Run.run_date, Run.id)
    ).all()
    production_list = []
    alerts = []
    for r, p in run_rows:
        yv = Decimal(str(r.yield_variance or 0))
        if abs(yv) > VARIANCE_TOLERANCE_PCT:
            alerts.append(f"Run #{r.id} ({p.name}): yield variance {yv:+.1f}%")
        cons_rows = db.execute(
            select(ProductionConsumption, Item)
            .join(Item, Item.id == ProductionConsumption.item_id)
            .where(ProductionConsumption.run_id == r.id)
        ).all()
        for c, it in cons_rows:
            cv = Decimal(str(c.variance_percent))
            if abs(cv) > VARIANCE_TOLERANCE_PCT:
                alerts.append(f"Run #{r.id} ({p.name}) {it.name}: consumption variance {cv:+.1f}%")
        production_list.append({
            "run_id": r.id,
            "run_date": r.run_date.isoformat(),
            "product": p.name,
            "expected": r.expected,
            "actual": r.actual,
            "damaged_pouches": r.damaged_pouches,
            "cartons_used": r.cartons_used,
            "yield_variance_percent": float(yv),
            "material_cost": float(r.material_cost),
            "labour": float(r.labour),
            "utilities": float(r.utilities),
            "total_cost": float(r.total_cost),
            "cost_per_packet": float(r.cost_per_packet),
        })

    invoices_ageing, customer_ageing = _build_receivables_ageing(db)

    return {
        "month": month_str,
        "sales": sales_rows,
        "gst_summary": gst_summary,
        "purchases": purchase_list,
        "purchase_total": float(cash(purchase_total)),
        "stock": stock_rows,
        "production": production_list,
        "variance_alerts": alerts,
        "receivables_invoices": invoices_ageing,
        "receivables_by_customer": customer_ageing,
    }


@router.get("/api/audit-log")
def audit_log(
    entity_type: Optional[str] = None,
    action: Optional[str] = None,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner")),
):
    stmt = (
        select(AuditLog, User)
        .outerjoin(User, User.id == AuditLog.performed_by_user_id)
        .order_by(AuditLog.audit_id.desc())
        .limit(500)
    )
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    rows = db.execute(stmt).all()
    return [
        {
            "audit_id": x.audit_id,
            "entity_type": x.entity_type,
            "entity_id": x.entity_id,
            "action": x.action,
            "performed_by_user_id": x.performed_by_user_id,
            "performed_by_username": u.username if u else None,
            "performed_by_role": u.role if u else None,
            "event_time": x.event_time.isoformat() if x.event_time else None,
            "details": x.details,
        }
        for x, u in rows
    ]


@router.get("/api/reports/receivables")
def receivables(db: Session = Depends(get_db), current: User = Depends(allow("admin", "auditor", "owner"))):
    invoice_list, _ = _build_receivables_ageing(db)
    return invoice_list


@router.get("/api/reports/receivables-ageing")
def receivables_ageing(db: Session = Depends(get_db), current: User = Depends(allow("admin", "auditor", "owner"))):
    invoice_list, by_customer = _build_receivables_ageing(db)
    return {"invoices": invoice_list, "by_customer": by_customer}


@router.get("/api/reports/monthly")
def monthly_report(
    month: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner")),
):
    return _build_monthly_data(db, month)


@router.get("/api/dashboard/owner")
def owner_dashboard(
    month: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current: User = Depends(allow("owner", "admin", "auditor")),
):
    monthly = _build_monthly_data(db, month)

    # Open orders / shortages
    open_orders = db.scalars(
        select(Order).where(Order.status.in_(["submitted", "stock_shortage", "approved", "invoiced"]))
    ).all()
    shortage_orders = [o for o in open_orders if o.status == "stock_shortage"]

    # Finished goods stock & product margins from latest run
    products = db.scalars(select(Product).order_by(Product.id)).all()
    product_margins = []
    total_fg_packets = Decimal("0.000")
    for p in products:
        fg_bal = item_balance(db, p.finished_item_id)
        total_fg_packets += fg_bal
        latest_run = db.scalar(
            select(Run).where(Run.product_id == p.id).order_by(Run.id.desc()).limit(1)
        )
        cpp = Decimal(str(latest_run.cost_per_packet)) if latest_run else None
        margin = cash(Decimal(str(p.price)) - cpp) if cpp is not None else None
        margin_pct = (
            float((margin / Decimal(str(p.price)) * 100).quantize(Decimal("0.1")))
            if margin is not None and p.price > 0
            else None
        )
        product_margins.append({
            "product_id": p.id,
            "product_name": p.name,
            "pack_size": p.pack_size,
            "selling_price": float(p.price),
            "finished_stock": float(fg_bal),
            "latest_cost_per_packet": float(cpp) if cpp is not None else None,
            "margin_per_packet": float(margin) if margin is not None else None,
            "margin_percent": margin_pct,
        })

    rm_value = sum(
        Decimal(str(s["closing_value"]))
        for s in monthly["stock"]
        if s["category"] != "finished_goods"
    )
    total_outstanding = sum(
        Decimal(str(c["total_outstanding"])) for c in monthly["receivables_by_customer"]
    )

    return {
        "month": monthly["month"],
        "kpis": {
            "month_sales": monthly["gst_summary"]["total"],
            "month_taxable": monthly["gst_summary"]["taxable"],
            "month_purchases": monthly["purchase_total"],
            "total_outstanding": float(cash(total_outstanding)),
            "rm_inventory_value": float(cash(rm_value)),
            "total_fg_packets": float(total_fg_packets),
            "open_orders_count": len(open_orders),
            "shortage_orders_count": len(shortage_orders),
            "production_runs_count": len(monthly["production"]),
        },
        "gst_summary": monthly["gst_summary"],
        "product_margins": product_margins,
        "variance_alerts": monthly["variance_alerts"],
        "receivables_by_customer": monthly["receivables_by_customer"],
    }


# -----------------------------------------------------------------------------
# CSV & EXCEL EXPORTS
# -----------------------------------------------------------------------------
@router.get("/api/reports/sales.csv")
def sales_csv(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner")),
):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["order_id", "customer_id", "customer_name", "product_id", "product_name", "salesman_id", "quantity", "status", "shortage"])
    query = (
        select(Order, Customer, Product)
        .join(Customer, Customer.id == Order.customer_id)
        .join(Product, Product.id == Order.product_id)
        .order_by(Order.id)
    )
    for order, cust, prod in db.execute(query).all():
        writer.writerow([order.id, order.customer_id, cust.name, order.product_id, prod.name, order.salesman_id, order.qty, order.status, order.shortage])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=sales.csv"},
    )


@router.get("/api/reports/gst.csv")
def gst_csv(
    month: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner")),
):
    data = _build_monthly_data(db, month)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Invoice No", "Date", "Customer", "State", "Product", "Qty", "Taxable (Rs)", "CGST (Rs)", "SGST (Rs)", "IGST (Rs)", "Total (Rs)"])
    for r in data["sales"]:
        writer.writerow([r["invoice_no"], r["invoice_date"], r["customer"], r["state"], r["product"], r["qty"], r["taxable"], r["cgst"], r["sgst"], r["igst"], r["total"]])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=gst_register_{data['month']}.csv"},
    )


@router.get("/api/reports/purchases.csv")
def purchases_csv(
    month: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner", "production")),
):
    data = _build_monthly_data(db, month)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Purchase ID", "Reference No", "Date", "Supplier", "Item", "Quantity", "Unit", "Unit Rate (Rs)", "Line Total (Rs)"])
    for r in data["purchases"]:
        writer.writerow([r["purchase_id"], r["reference_no"], r["purchase_date"], r["supplier"], r["item"], r["quantity"], r["unit"], r["unit_rate"], r["line_total"]])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=purchases_{data['month']}.csv"},
    )


@router.get("/api/reports/stock.csv")
def stock_csv(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["item_id", "item_name", "category", "unit", "avg_rate", "closing_balance", "stock_value"])
    for item in db.scalars(select(Item).order_by(Item.id)):
        bal = item_balance(db, item.id)
        val = cash(bal * Decimal(str(item.avg_rate)))
        writer.writerow([item.id, item.name, item.category, item.unit, item.avg_rate, bal, val])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=stock.csv"},
    )


@router.get("/api/reports/production.csv")
def production_csv(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "production", "auditor", "owner")),
):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "run_id", "product_id", "expected", "actual", "damaged_pouches", "cartons_used",
        "yield_variance_percent", "oil_variance_percent", "material_cost", "labour",
        "utilities", "total_cost", "cost_per_packet", "run_date",
    ])
    for run in db.scalars(select(Run).order_by(Run.id)):
        writer.writerow([
            run.id, run.product_id, run.expected, run.actual, run.damaged_pouches,
            run.cartons_used, run.yield_variance, run.oil_variance, run.material_cost,
            run.labour, run.utilities, run.total_cost, run.cost_per_packet, run.run_date,
        ])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=production.csv"},
    )


@router.get("/api/reports/receivables.csv")
def receivables_csv(db: Session = Depends(get_db), current: User = Depends(allow("admin", "auditor", "owner"))):
    invoices, _ = _build_receivables_ageing(db)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Invoice No", "Invoice Date", "Customer", "State", "Total", "Paid", "Outstanding", "Days", "Ageing Bucket", "Dispatched"])
    for r in invoices:
        writer.writerow([r["invoice_no"], r["invoice_date"], r["customer"], r["customer_state"], r["total"], r["paid"], r["outstanding"], r["days"], r["bucket"], r["dispatched"]])
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=receivables_ageing.csv"},
    )


@router.get("/api/reports/sales.xlsx")
def sales_xlsx(db: Session = Depends(get_db), current: User = Depends(allow("admin", "auditor", "owner"))):
    wb = Workbook()
    ws = wb.active
    ws.title = "Sales Register"
    ws.append(["Invoice No", "Date", "Customer", "State", "Product", "Qty", "Taxable (Rs)", "CGST (Rs)", "SGST (Rs)", "IGST (Rs)", "Total (Rs)", "Paid (Rs)", "Dispatched", "Status"])
    rows = db.execute(
        select(Invoice, Order, Customer, Product)
        .join(Order, Order.id == Invoice.order_id)
        .join(Customer, Customer.id == Order.customer_id)
        .join(Product, Product.id == Order.product_id)
        .order_by(Invoice.invoice_date, Invoice.id)
    ).all()
    for inv, o, c, p in rows:
        ws.append([
            inv.invoice_no, inv.invoice_date.isoformat(), c.name, c.state, p.name, o.qty,
            float(inv.taxable), float(inv.cgst), float(inv.sgst), float(inv.igst),
            float(inv.total), float(inv.paid), "Yes" if inv.dispatched else "No", inv.status,
        ])
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=sales_register.xlsx"},
    )


@router.get("/api/reports/monthly.xlsx")
def monthly_xlsx(
    month: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner")),
):
    data = _build_monthly_data(db, month)
    wb = Workbook()

    ws_sales = wb.active
    ws_sales.title = "Sales & GST"
    ws_sales.append(["Invoice No", "Date", "Customer", "State", "Product", "Qty", "Taxable", "CGST", "SGST", "IGST", "Total", "Paid", "Dispatched"])
    for r in data["sales"]:
        ws_sales.append([r["invoice_no"], r["invoice_date"], r["customer"], r["state"], r["product"], r["qty"], r["taxable"], r["cgst"], r["sgst"], r["igst"], r["total"], r["paid"], "Yes" if r["dispatched"] else "No"])
    g = data["gst_summary"]
    ws_sales.append(["TOTAL", "", "", "", "", "", g["taxable"], g["cgst"], g["sgst"], g["igst"], g["total"], "", ""])

    ws_pur = wb.create_sheet("Purchases")
    ws_pur.append(["Purchase ID", "Reference", "Date", "Supplier", "Item", "Qty", "Unit", "Unit Rate", "Line Total"])
    for r in data["purchases"]:
        ws_pur.append([r["purchase_id"], r["reference_no"], r["purchase_date"], r["supplier"], r["item"], r["quantity"], r["unit"], r["unit_rate"], r["line_total"]])

    ws_stk = wb.create_sheet("Stock Summary")
    ws_stk.append(["Item ID", "Name", "Category", "Unit", "Opening", "Receipts", "Issues", "Closing", "Avg Rate", "Stock Value"])
    for r in data["stock"]:
        ws_stk.append([r["item_id"], r["name"], r["category"], r["unit"], r["opening"], r["receipts"], r["issues"], r["closing"], r["avg_rate"], r["closing_value"]])

    ws_prod = wb.create_sheet("Production")
    ws_prod.append(["Run ID", "Date", "Product", "Expected", "Actual", "Damaged Pouches", "Cartons", "Yield Var %", "Material Cost", "Labour", "Utilities", "Total Cost", "Cost/Packet"])
    for r in data["production"]:
        ws_prod.append([r["run_id"], r["run_date"], r["product"], r["expected"], r["actual"], r["damaged_pouches"], r["cartons_used"], r["yield_variance_percent"], r["material_cost"], r["labour"], r["utilities"], r["total_cost"], r["cost_per_packet"]])

    ws_age = wb.create_sheet("Receivables Ageing")
    ws_age.append(["Customer", "State", "Total Invoiced", "Total Paid", "0-30 Days", "31-60 Days", "60+ Days", "Outstanding"])
    for r in data["receivables_by_customer"]:
        ws_age.append([r["customer_name"], r["state"], r["total_invoiced"], r["total_paid"], r["bucket_0_30"], r["bucket_31_60"], r["bucket_60_plus"], r["total_outstanding"]])

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename=monthly_report_{data['month']}.xlsx"},
    )
