"""Authentication, health check, and company configuration endpoints."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.auth import create_access_token, get_user, verify_password
from app.config import SELLER_ADDRESS, SELLER_GSTIN, SELLER_NAME, SELLER_STATE, VARIANCE_TOLERANCE_PCT
from app.database import get_db
from app.models import User

router = APIRouter()


class LoginInput(BaseModel):
    username: str
    password: str


@router.get("/")
def root():
    return {
        "message": "NIT Trichy Unified Order-to-Audit System API",
        "status": "running",
        "documentation": "/docs",
        "schema": "/openapi.json",
    }


@router.get("/api/health")
def health(db: Session = Depends(get_db)):
    try:
        db.execute(select(1))
        return {"status": "ok", "database": "connected"}
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database connection failed")


@router.post("/api/login")
def login(data: LoginInput, db: Session = Depends(get_db)):
    current = db.scalar(select(User).where(User.username == data.username.strip()))
    if not current or not verify_password(data.password, current.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    token = create_access_token(current)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {
            "id": current.id,
            "username": current.username,
            "full_name": current.full_name or current.username,
            "role": current.role,
        },
    }


@router.get("/api/me")
def me(current: User = Depends(get_user)):
    return {
        "id": current.id,
        "username": current.username,
        "full_name": current.full_name or current.username,
        "role": current.role,
    }


@router.get("/api/config/company")
def company_config(current: User = Depends(get_user)):
    return {
        "seller_name": SELLER_NAME,
        "seller_address": SELLER_ADDRESS,
        "seller_state": SELLER_STATE,
        "seller_gstin": SELLER_GSTIN,
        "variance_tolerance_pct": float(VARIANCE_TOLERANCE_PCT),
    }
