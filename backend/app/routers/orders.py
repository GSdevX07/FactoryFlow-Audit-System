"""Sales orders, admin verification/editing/approval/rejection, GST invoicing, PDF, credit-note cancellation & separate dispatch."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import allow, get_user
from app.config import SELLER_GSTIN, SELLER_STATE
from app.database import get_db
from app.finance import cash, gst_split, next_fy_sequence
from app.ledger import add_audit, add_movement, item_balance
from app.models import (
    CreditNote, Customer, Dispatch, Invoice, Item, Order, Product, User,
)
from app.pdf_generator import generate_invoice_pdf

router = APIRouter()


class OrderInput(BaseModel):
    customer_id: int
    quantity: int = Field(gt=0)
    product_id: int = 1
    notes: Optional[str] = Field(default=None, max_length=500)


class OrderUpdateInput(BaseModel):
    customer_id: Optional[int] = None
    product_id: Optional[int] = None
    quantity: Optional[int] = Field(default=None, gt=0)
    notes: Optional[str] = Field(default=None, max_length=500)


class RejectInput(BaseModel):
    reason: str = Field(default="Rejected by admin", max_length=255)


class CancelInvoiceInput(BaseModel):
    reason: str = Field(default="Cancelled via credit note", min_length=2, max_length=255)


class InvoiceInput(BaseModel):
    invoice_date: Optional[date] = None


class DispatchInput(BaseModel):
    dispatch_date: Optional[date] = None


@router.post("/api/orders")
def create_order(
    data: OrderInput,
    db: Session = Depends(get_db),
    current: User = Depends(allow("salesman", "admin")),
):
    customer = db.get(Customer, data.customer_id)
    product = db.get(Product, data.product_id)
    if not customer or not product:
        raise HTTPException(status_code=404, detail="Customer or product not found")

    available = int(item_balance(db, product.finished_item_id))
    shortage = max(0, data.quantity - available)
    status = "stock_shortage" if shortage > 0 else "submitted"

    now = datetime.utcnow()
    order = Order(
        customer_id=customer.id,
        salesman_id=current.id,
        product_id=product.id,
        qty=data.quantity,
        status=status,
        shortage=shortage,
        notes=data.notes,
        created_at=now,
        updated_at=now,
    )
    db.add(order)
    db.flush()
    add_audit(
        db,
        current.id,
        "order",
        order.id,
        "submitted",
        f"Customer={customer.name}; product={product.name}; qty={order.qty}; available={available}; shortage={shortage}",
    )
    db.commit()
    return {
        "id": order.id,
        "status": order.status,
        "quantity": order.qty,
        "available_finished_stock": available,
        "shortage": shortage,
    }


@router.get("/api/orders")
def get_orders(
    db: Session = Depends(get_db),
    current: User = Depends(allow("salesman", "admin", "auditor", "owner")),
):
    query = (
        select(Order, Customer, Product, User)
        .join(Customer, Customer.id == Order.customer_id)
        .join(Product, Product.id == Order.product_id)
        .join(User, User.id == Order.salesman_id)
        .order_by(Order.id.desc())
    )
    if current.role == "salesman":
        query = query.where(Order.salesman_id == current.id)

    rows = db.execute(query).all()
    invoices_by_order = (
        {}
        if current.role == "salesman"
        else {inv.order_id: inv for inv in db.scalars(select(Invoice)).all()}
    )
    output = []
    for o, c, p, u in rows:
        inv = invoices_by_order.get(o.id)
        output.append({
            "id": o.id,
            "customer_id": o.customer_id,
            "customer_name": c.name,
            "customer_state": c.state,
            "product_id": o.product_id,
            "product_name": p.name,
            "pack_size": p.pack_size,
            "salesman_id": o.salesman_id,
            "salesman_name": u.full_name or u.username,
            "quantity": o.qty,
            "status": o.status,
            "shortage": o.shortage,
            "notes": o.notes,
            "invoice_id": inv.id if inv else None,
            "invoice_no": inv.invoice_no if inv else None,
            "invoice_status": inv.status if inv else None,
            "dispatched": inv.dispatched if inv else False,
            "created_at": o.created_at.isoformat() if o.created_at else None,
        })
    return output


@router.put("/api/orders/{order_id}")
def update_order(
    order_id: int,
    data: OrderUpdateInput,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "salesman")),
):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if current.role == "salesman" and order.salesman_id != current.id:
        raise HTTPException(status_code=403, detail="Salesman can only edit their own orders")
    if order.status not in ("submitted", "stock_shortage"):
        raise HTTPException(status_code=409, detail=f"Cannot edit order in status '{order.status}'")

    old_summary = f"customer_id={order.customer_id}, product_id={order.product_id}, qty={order.qty}"
    if data.customer_id is not None:
        if not db.get(Customer, data.customer_id):
            raise HTTPException(status_code=404, detail="Customer not found")
        order.customer_id = data.customer_id
    if data.product_id is not None:
        if not db.get(Product, data.product_id):
            raise HTTPException(status_code=404, detail="Product not found")
        order.product_id = data.product_id
    if data.quantity is not None:
        order.qty = data.quantity
    if data.notes is not None:
        order.notes = data.notes

    product = db.get(Product, order.product_id)
    available = int(item_balance(db, product.finished_item_id))
    order.shortage = max(0, order.qty - available)
    order.status = "stock_shortage" if order.shortage > 0 else "submitted"
    order.updated_at = datetime.utcnow()

    new_summary = f"customer_id={order.customer_id}, product_id={order.product_id}, qty={order.qty}, shortage={order.shortage}"
    add_audit(db, current.id, "order", order.id, "edited", f"Old: [{old_summary}] -> New: [{new_summary}]")
    db.commit()
    return {
        "id": order.id,
        "status": order.status,
        "quantity": order.qty,
        "shortage": order.shortage,
        "available_finished_stock": available,
    }


@router.post("/api/orders/{order_id}/approve")
def approve_order(order_id: int, db: Session = Depends(get_db), current: User = Depends(allow("admin"))):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status not in ("submitted", "stock_shortage"):
        raise HTTPException(status_code=409, detail=f"Cannot approve order in status {order.status}")

    product = db.get(Product, order.product_id)
    available = int(item_balance(db, product.finished_item_id))
    order.shortage = max(0, order.qty - available)
    order.status = "stock_shortage" if order.shortage > 0 else "approved"
    order.updated_at = datetime.utcnow()

    add_audit(
        db,
        current.id,
        "order",
        order.id,
        "approved" if not order.shortage else "shortage_detected",
        f"Product={product.name}; available={available}; requested={order.qty}; shortage={order.shortage}",
    )
    db.commit()
    return {"status": order.status, "shortage": order.shortage, "available_finished_stock": available}


@router.post("/api/orders/{order_id}/reject")
def reject_order(
    order_id: int,
    data: Optional[RejectInput] = None,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin")),
):
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    if order.status not in ("submitted", "stock_shortage", "approved"):
        raise HTTPException(status_code=409, detail=f"Cannot reject order in status {order.status}")

    reason = data.reason if data else "Rejected by admin"
    order.status = "rejected"
    order.updated_at = datetime.utcnow()
    add_audit(db, current.id, "order", order.id, "rejected", reason)
    db.commit()
    return {"id": order.id, "status": order.status, "reason": reason}


@router.post("/api/orders/{order_id}/invoice")
def create_invoice(
    order_id: int,
    data: Optional[InvoiceInput] = None,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin")),
):
    order = db.query(Order).filter(Order.id == order_id).with_for_update().first()
    if order is None or order.status != "approved":
        raise HTTPException(status_code=400, detail="Order must be approved before invoicing")
    existing = db.scalar(select(Invoice).where(Invoice.order_id == order.id))
    if existing and existing.status == "posted":
        raise HTTPException(status_code=409, detail="Invoice already exists for this order")

    customer = db.get(Customer, order.customer_id)
    product = db.get(Product, order.product_id)

    inv_date = data.invoice_date if (data and data.invoice_date) else date.today()
    taxable = cash(Decimal(order.qty) * Decimal(str(product.price)))
    intra_state = customer.state.strip().lower() == SELLER_STATE.strip().lower()
    cgst, sgst, igst = gst_split(taxable, Decimal(str(product.gst)), intra_state)
    total = cash(taxable + cgst + sgst + igst)

    inv_no = next_fy_sequence(db, Invoice.invoice_no, "INV", inv_date)

    # Note: Invoicing and dispatch are strictly separated. Stock is NOT deducted here.
    invoice = Invoice(
        order_id=order.id,
        invoice_no=inv_no,
        invoice_date=inv_date,
        taxable=taxable,
        cgst=cgst,
        sgst=sgst,
        igst=igst,
        total=total,
        paid=Decimal("0.00"),
        dispatched=False,
        status="posted",
        seller_gstin=SELLER_GSTIN,
        created_by=current.id,
        created_at=datetime.utcnow(),
    )
    db.add(invoice)
    order.status = "invoiced"
    order.updated_at = datetime.utcnow()
    db.flush()

    add_audit(
        db,
        current.id,
        "invoice",
        invoice.id,
        "created",
        f"{invoice.invoice_no} customer={customer.name} ({'CGST+SGST' if intra_state else 'IGST'}) total={invoice.total}",
    )
    db.commit()
    return {
        "invoice_id": invoice.id,
        "invoice_no": invoice.invoice_no,
        "invoice_date": invoice.invoice_date.isoformat(),
        "seller_gstin": invoice.seller_gstin,
        "taxable": float(taxable),
        "cgst": float(cgst),
        "sgst": float(sgst),
        "igst": float(igst),
        "total": float(invoice.total),
        "dispatched": invoice.dispatched,
    }


@router.get("/api/invoices")
def list_invoices(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner")),
):
    rows = db.execute(
        select(Invoice, Order, Customer, Product)
        .join(Order, Order.id == Invoice.order_id)
        .join(Customer, Customer.id == Order.customer_id)
        .join(Product, Product.id == Order.product_id)
        .order_by(Invoice.id.desc())
    ).all()
    return [
        {
            "invoice_id": inv.id,
            "invoice_no": inv.invoice_no,
            "invoice_date": inv.invoice_date.isoformat(),
            "order_id": o.id,
            "customer_id": c.id,
            "customer_name": c.name,
            "customer_state": c.state,
            "product_name": p.name,
            "quantity": o.qty,
            "taxable": float(inv.taxable),
            "cgst": float(inv.cgst),
            "sgst": float(inv.sgst),
            "igst": float(inv.igst),
            "total": float(inv.total),
            "paid": float(inv.paid),
            "outstanding": float(cash(Decimal(str(inv.total)) - Decimal(str(inv.paid)))),
            "dispatched": inv.dispatched,
            "status": inv.status,
            "seller_gstin": inv.seller_gstin or SELLER_GSTIN,
        }
        for inv, o, c, p in rows
    ]


@router.get("/api/invoices/{invoice_id}")
def get_invoice(
    invoice_id: int,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner")),
):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    o = db.get(Order, inv.order_id)
    c = db.get(Customer, o.customer_id)
    p = db.get(Product, o.product_id)
    salesman = db.get(User, o.salesman_id)
    notes = db.scalars(select(CreditNote).where(CreditNote.invoice_id == inv.id)).all()
    return {
        "invoice_id": inv.id,
        "invoice_no": inv.invoice_no,
        "invoice_date": inv.invoice_date.isoformat(),
        "order_id": o.id,
        "customer": {"id": c.id, "name": c.name, "state": c.state, "gstin": c.gstin, "address": c.address},
        "product": {"id": p.id, "name": p.name, "pack_size": p.pack_size, "hsn": p.hsn, "price": float(p.price), "gst": float(p.gst)},
        "salesman": salesman.full_name or salesman.username,
        "quantity": o.qty,
        "taxable": float(inv.taxable),
        "cgst": float(inv.cgst),
        "sgst": float(inv.sgst),
        "igst": float(inv.igst),
        "total": float(inv.total),
        "paid": float(inv.paid),
        "outstanding": float(cash(Decimal(str(inv.total)) - Decimal(str(inv.paid)))),
        "dispatched": inv.dispatched,
        "status": inv.status,
        "seller_gstin": inv.seller_gstin or SELLER_GSTIN,
        "credit_notes": [
            {"credit_no": n.credit_no, "credit_date": n.credit_date.isoformat(), "amount": float(n.amount), "reason": n.reason}
            for n in notes
        ],
    }


@router.get("/api/invoices/{invoice_id}/pdf")
def invoice_pdf(
    invoice_id: int,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner")),
):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found")
    o = db.get(Order, inv.order_id)
    c = db.get(Customer, o.customer_id)
    p = db.get(Product, o.product_id)
    s = db.get(User, o.salesman_id)
    pdf_bytes = generate_invoice_pdf(inv, o, c, p, s)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={inv.invoice_no}.pdf"},
    )


@router.post("/api/invoices/{invoice_id}/dispatch")
def dispatch_invoice(
    invoice_id: int,
    data: Optional[DispatchInput] = None,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin")),
):
    try:
        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).with_for_update().first()
        if invoice is None:
            raise HTTPException(status_code=404, detail="Invoice not found")
        if invoice.status != "posted":
            raise HTTPException(status_code=409, detail="Cancelled invoice cannot be dispatched")
        if invoice.dispatched:
            raise HTTPException(status_code=409, detail="Invoice has already been dispatched")

        order = db.query(Order).filter(Order.id == invoice.order_id).with_for_update().first()
        product = db.get(Product, order.product_id)
        finished = db.query(Item).filter(Item.id == product.finished_item_id).with_for_update().first()
        if finished is None:
            raise HTTPException(status_code=500, detail=f"Finished goods item for {product.name} not configured")

        available = item_balance(db, finished.id)
        if available < Decimal(order.qty):
            raise HTTPException(
                status_code=409,
                detail=f"Insufficient finished stock for {product.name}: {available} available, {order.qty} required",
            )

        d_date = data.dispatch_date if (data and data.dispatch_date) else date.today()
        dispatch = Dispatch(
            invoice_id=invoice.id,
            dispatch_date=d_date,
            product_id=order.product_id,
            quantity_dispatched=order.qty,
            status="dispatched",
            created_by=current.id,
            created_at=datetime.utcnow(),
        )
        db.add(dispatch)
        db.flush()

        add_movement(
            db,
            finished.id,
            Decimal(-order.qty),
            f"dispatch:{dispatch.dispatch_id}",
            "dispatch",
            dispatch.dispatch_id,
            notes=f"Dispatched vs {invoice.invoice_no}",
            created_by=current.id,
        )
        invoice.dispatched = True
        order.status = "dispatched"
        order.updated_at = datetime.utcnow()
        add_audit(
            db,
            current.id,
            "dispatch",
            dispatch.dispatch_id,
            "dispatched",
            f"Dispatched {order.qty} packets of {product.name} against {invoice.invoice_no}",
        )
        db.commit()
        return {
            "dispatch_id": dispatch.dispatch_id,
            "invoice_id": invoice.id,
            "invoice_no": invoice.invoice_no,
            "product_name": product.name,
            "quantity_dispatched": order.qty,
            "status": "dispatched",
            "remaining_finished_stock": float(item_balance(db, finished.id)),
        }
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=f"Dispatch conflict: {str(exc.orig)}")
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Dispatch transaction failed")


@router.post("/api/invoices/{invoice_id}/cancel")
def cancel_invoice(
    invoice_id: int,
    data: CancelInvoiceInput,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin")),
):
    """Posted invoices are never deleted: cancel via Credit Note + return dispatched stock if any."""
    try:
        invoice = db.query(Invoice).filter(Invoice.id == invoice_id).with_for_update().first()
        if invoice is None:
            raise HTTPException(status_code=404, detail="Invoice not found")
        if invoice.status != "posted":
            raise HTTPException(status_code=409, detail="Only a posted invoice can be cancelled")
        if Decimal(str(invoice.paid)) > 0:
            raise HTTPException(status_code=409, detail="Cannot cancel an invoice that already has payments recorded")

        order = db.query(Order).filter(Order.id == invoice.order_id).with_for_update().first()
        product = db.get(Product, order.product_id)

        cn_date = date.today()
        cn_no = next_fy_sequence(db, CreditNote.credit_no, "CN", cn_date)
        cn = CreditNote(
            invoice_id=invoice.id,
            credit_no=cn_no,
            credit_date=cn_date,
            amount=invoice.total,
            reason=data.reason.strip(),
            created_by=current.id,
            created_at=datetime.utcnow(),
        )
        db.add(cn)
        db.flush()

        stock_returned = False
        if invoice.dispatched:
            add_movement(
                db,
                product.finished_item_id,
                Decimal(order.qty),
                f"credit_note:{cn.id}",
                "credit_note",
                cn.id,
                notes=f"Stock returned on cancellation {cn_no} for {invoice.invoice_no}",
                created_by=current.id,
            )
            invoice.dispatched = False
            stock_returned = True

        invoice.status = "cancelled"
        order.status = "approved"
        order.updated_at = datetime.utcnow()

        add_audit(
            db,
            current.id,
            "invoice",
            invoice.id,
            "cancelled",
            f"Cancelled {invoice.invoice_no} via {cn_no} (stock_returned={stock_returned}): {data.reason}",
        )
        db.commit()
        return {
            "invoice_id": invoice.id,
            "invoice_no": invoice.invoice_no,
            "status": "cancelled",
            "credit_no": cn_no,
            "stock_returned": stock_returned,
            "finished_stock_balance": float(item_balance(db, product.finished_item_id)),
        }
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Invoice cancellation failed")


@router.get("/api/dispatches")
def list_dispatches(
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin", "auditor", "owner")),
):
    rows = db.execute(
        select(Dispatch, Invoice, Product)
        .join(Invoice, Invoice.id == Dispatch.invoice_id)
        .join(Product, Product.id == Dispatch.product_id)
        .order_by(Dispatch.dispatch_id.desc())
    ).all()
    return [
        {
            "dispatch_id": d.dispatch_id,
            "invoice_id": inv.id,
            "invoice_no": inv.invoice_no,
            "product_id": p.id,
            "product_name": p.name,
            "quantity_dispatched": d.quantity_dispatched,
            "dispatch_date": d.dispatch_date.isoformat(),
            "status": d.status,
        }
        for d, inv, p in rows
    ]
