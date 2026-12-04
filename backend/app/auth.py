"""Authentication, password hashing, JWT expiry validation, and strict DB-backed RBAC."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from jose import ExpiredSignatureError, JWTError, jwt
from sqlalchemy.orm import Session

from app.config import SECRET, TOKEN_HOURS
from app.database import get_db
from app.models import User

oauth = OAuth2PasswordBearer(tokenUrl="/api/login")

VALID_ROLES = {"salesman", "admin", "production", "auditor", "owner"}


def hash_password(password: str) -> str:
    pw_bytes = password.encode("utf-8")[:72]
    return bcrypt.hashpw(pw_bytes, bcrypt.gensalt(rounds=10)).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    if not password_hash:
        return False
    if password_hash.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("utf-8"))
        except ValueError:
            return False
    try:
        from werkzeug.security import check_password_hash
        return check_password_hash(password_hash, password)
    except Exception:
        return False


def create_access_token(user: User, expires_delta: timedelta | None = None) -> str:
    now = datetime.now(timezone.utc)
    exp = now + (expires_delta if expires_delta is not None else timedelta(hours=TOKEN_HOURS))
    return jwt.encode(
        {"sub": str(user.id), "iat": int(now.timestamp()), "exp": int(exp.timestamp())},
        SECRET,
        algorithm="HS256",
    )


def get_user(token: str = Depends(oauth), db: Session = Depends(get_db)) -> User:
    try:
        payload = jwt.decode(
            token,
            SECRET,
            algorithms=["HS256"],
            options={"require_exp": True, "verify_exp": True, "require_sub": True},
        )
        user_id = int(payload["sub"])
    except ExpiredSignatureError:
        raise HTTPException(
            status_code=401,
            detail="Token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        )
    except (JWTError, ValueError, TypeError, KeyError):
        raise HTTPException(
            status_code=401,
            detail="Invalid authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    current = db.get(User, user_id)
    if not current:
        raise HTTPException(
            status_code=401,
            detail="User no longer exists",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return current


def _normalized_role(role: str) -> str:
    if role == "accountant":
        return "auditor"
    return role


def allow(*roles: str):
    """Enforce exact role membership against the live DB user. Owner never bypasses."""
    allowed = {_normalized_role(r) for r in roles}

    def checker(current: User = Depends(get_user)) -> User:
        if _normalized_role(current.role) not in allowed:
            raise HTTPException(
                status_code=403,
                detail=f"Role '{current.role}' is not permitted for this action",
            )
        return current

    return checker
