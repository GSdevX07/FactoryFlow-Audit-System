"""Movement-based stock ledger and transactionally consistent audit logging."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.finance import qty
from app.models import AuditLog, Movement


def item_balance(db: Session, item_id: int) -> Decimal:
    total = db.scalar(
        select(func.coalesce(func.sum(Movement.delta), 0)).where(Movement.item_id == item_id)
    )
    return qty(total or 0)


def add_movement(
    db: Session,
    item_id: int,
    delta: Decimal,
    source: str,
    reference_type: str,
    reference_id: Optional[int],
    notes: Optional[str] = None,
    created_by: Optional[int] = None,
) -> Movement:
    row = Movement(
        item_id=item_id,
        delta=qty(delta),
        source=source[:100],
        created_at=datetime.utcnow(),
        reference_type=reference_type,
        reference_id=reference_id,
        notes=notes[:255] if notes else None,
        created_by=created_by,
    )
    db.add(row)
    return row


def add_audit(
    db: Session,
    user_id: Optional[int],
    entity_type: str,
    entity_id: int,
    action: str,
    details: str,
) -> AuditLog:
    """Append an audit log row in the caller's active transaction (never commits independently)."""
    row = AuditLog(
        entity_type=entity_type,
        entity_id=entity_id,
        action=action,
        performed_by_user_id=user_id,
        event_time=datetime.utcnow(),
        details=details,
    )
    db.add(row)
    return row
