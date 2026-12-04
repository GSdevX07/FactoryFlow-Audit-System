"""Customer payments, overpayment validation, and payment register."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import allow, get_user
from app.database import get_db
from app.finance import cash
from app.ledger import add_audit
from app.models import Customer, Invoice, Order, Payment, User

router = APIRouter()


class PaymentInput(BaseModel):
    invoice_id: int
    amount: Decimal = Field(gt=0)
    method: str = Field(default="Bank", max_length=30)
    payment_date: Optional[date] = None
    notes: Optional[str] = Field(default="", max_length=255)


@router.post("/api/payments")
def record_payment(
    data: PaymentInput,
    db: Session = Depends(get_db),
    current: User = Depends(allow("admin")),
):
    try:
        invoice = db.query(Invoice).filter(Invoice.id == data.invoice_id).with_for_update().first()
        if invoice is None:
            raise HTTPException(status_code=404, detail="Invoice not found")
        if invoice.status != "posted":
            raise HTTPException(status_code=409, detail="Cannot record payment against a cancelled invoice")

        order = db.get(Order, invoice.order_id)
        already_paid = db.scalar(
            select(func.coalesce(func.sum(Payment.amount), 0)).where(Payment.invoice_id == invoice.id)
        )
        paid_dec = cash(already_paid or 0)
        amount_dec = cash(data.amount)
        new_paid = cash(paid_dec + amount_dec)

        if new_paid > Decimal(str(invoice.total)):
            raise HTTPException(status_code=400, detail="Payment exceeds invoice outstanding balance")

        payment = Payment(
            customer_id=order.customer_id,
            invoice_id=invoice.id,
            amount=amount_dec,
            method=(data.method or "Bank").strip(),
            payment_date=data.payment_date or date.today(),
            received_by=current.id,
            notes=(data.notes or "").strip(),
        )
        db.add(payment)
        invoice.paid = new_paid
        db.flush()

        outstanding = cash(Decimal(str(invoice.total)) - new_paid)
        add_audit(
            db,
            current.id,
            "payment",
            payment.id,
            "received",
            f"Received {payment.amount} ({payment.method}) against {invoice.invoice_no}; outstanding={outstanding}",
        )
        db.commit()
        return {
            "payment_id": payment.id,
            "invoice_id": invoice.id,
            "invoice_no": invoice.invoice_no,
            "amount": float(payment.amount),
            "paid": float(invoice.paid),
            "outstanding": float(outstanding),
            "method": payment.method,
            "payment_date": payment.payment_date.isoformat(),
        }
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError:
        db.rollback()
        raise HTTPException(status_code=500, detail="Payment transaction failed")


@router.get("/api/payments")
def list_payments(db: Session = Depends(get_db), current: User = Depends(allow("admin", "auditor", "owner"))):
    rows = db.execute(
        select(Payment, Invoice, Customer)
        .join(Invoice, Invoice.id == Payment.invoice_id)
        .join(Customer, Customer.id == Payment.customer_id)
        .order_by(Payment.id.desc())
    ).all()
    return [
        {
            "payment_id": p.id,
            "invoice_id": inv.id,
            "invoice_no": inv.invoice_no,
            "customer_id": c.id,
            "customer_name": c.name,
            "amount": float(p.amount),
            "method": p.method,
            "payment_date": p.payment_date.isoformat(),
            "notes": p.notes or "",
        }
        for p, inv, c in rows
    ]
