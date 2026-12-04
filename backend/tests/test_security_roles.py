"""Comprehensive JWT security and 5-role RBAC matrix tests."""
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

TEST_DB_PATH = os.path.join(os.path.dirname(__file__), "security_test.db").replace(os.sep, "/")
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["JWT_SECRET"] = "unit-test-strong-secret-key-at-least-32-chars"
os.environ["APP_ENV"] = "test"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.auth import create_access_token  # noqa: E402
from app.config import SECRET, load_jwt_secret  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.seed import seed_benchmark_data  # noqa: E402

client = TestClient(app)


def reset_and_seed_with_sample_workflow():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_benchmark_data(db)
    finally:
        db.close()

    # Seed one completed order -> approved -> invoiced -> dispatched -> paid
    # and one order from sales_b so cross-salesman isolation is tested.
    sa = headers("sales_a")
    sb = headers("sales_b")
    ad = headers("admin")

    o1 = client.post("/api/orders", headers=sa, json={"customer_id": 1, "product_id": 1, "quantity": 10}).json()["id"]
    o2 = client.post("/api/orders", headers=sb, json={"customer_id": 2, "product_id": 1, "quantity": 5}).json()["id"]
    client.post(f"/api/orders/{o1}/approve", headers=ad)
    inv1 = client.post(f"/api/orders/{o1}/invoice", headers=ad).json()["invoice_id"]
    client.post(f"/api/invoices/{inv1}/dispatch", headers=ad)
    client.post("/api/payments", headers=ad, json={"invoice_id": inv1, "amount": 100})
    return o1, o2, inv1


def login(username: str):
    return client.post("/api/login", json={"username": username, "password": "Demo@123"})


def headers(username: str) -> dict[str, str]:
    r = login(username)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# -----------------------------------------------------------------------------
# 1. JWT & CREDENTIAL SECURITY TESTS
# -----------------------------------------------------------------------------
def test_production_rejects_weak_or_missing_jwt_secret(monkeypatch):
    monkeypatch.setattr("app.config.APP_ENV", "production")
    monkeypatch.setenv("JWT_SECRET", "")
    with pytest.raises(RuntimeError):
        load_jwt_secret()

    monkeypatch.setenv("JWT_SECRET", "local-change-me")
    with pytest.raises(RuntimeError):
        load_jwt_secret()

    monkeypatch.setenv("JWT_SECRET", "short-secret")
    with pytest.raises(RuntimeError):
        load_jwt_secret()

    monkeypatch.setenv("JWT_SECRET", "A" * 40)
    assert load_jwt_secret() == "A" * 40


def test_jwt_expiry_and_invalid_tokens_return_401():
    reset_and_seed_with_sample_workflow()
    db = SessionLocal()
    admin_user = db.scalar(select(User).where(User.username == "admin"))
    db.close()

    # Expired token -> 401
    expired_tok = create_access_token(admin_user, expires_delta=timedelta(seconds=-10))
    r_exp = client.get("/api/me", headers={"Authorization": f"Bearer {expired_tok}"})
    assert r_exp.status_code == 401

    # Token without exp claim -> 401
    no_exp_tok = jwt.encode({"sub": str(admin_user.id)}, SECRET, algorithm="HS256")
    assert client.get("/api/me", headers={"Authorization": f"Bearer {no_exp_tok}"}).status_code == 401

    # Tampered/wrong secret token -> 401
    bad_tok = jwt.encode(
        {"sub": str(admin_user.id), "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())},
        "wrong-secret-key-000000000000000000",
        algorithm="HS256",
    )
    assert client.get("/api/me", headers={"Authorization": f"Bearer {bad_tok}"}).status_code == 401

    # Non-existent user ID -> 401
    ghost_tok = jwt.encode(
        {"sub": "99999", "exp": int((datetime.now(timezone.utc) + timedelta(hours=1)).timestamp())},
        SECRET,
        algorithm="HS256",
    )
    assert client.get("/api/me", headers={"Authorization": f"Bearer {ghost_tok}"}).status_code == 401

    # Unauthenticated -> 401
    assert client.get("/api/orders").status_code == 401


def test_role_checked_against_live_db_user_and_no_password_leaks():
    _, _, inv1 = reset_and_seed_with_sample_workflow()
    admin_hdrs = headers("admin")

    # Verify login & /api/me & audit-log never leak password or password_hash
    login_json = json.dumps(login("admin").json())
    me_json = json.dumps(client.get("/api/me", headers=admin_hdrs).json())
    audit_json = json.dumps(client.get("/api/audit-log", headers=admin_hdrs).json())
    for payload in (login_json, me_json, audit_json):
        assert "password_hash" not in payload
        assert "Demo@123" not in payload
        assert "$2b$" not in payload

    # Downgrade admin in DB to auditor; existing token must immediately lose admin write privileges!
    db = SessionLocal()
    u = db.scalar(select(User).where(User.username == "admin"))
    u.role = "auditor"
    db.commit()
    db.close()

    r = client.post("/api/payments", headers=admin_hdrs, json={"invoice_id": inv1, "amount": 10})
    assert r.status_code == 403


# -----------------------------------------------------------------------------
# 2. EXHAUSTIVE 5-ROLE PERMISSION MATRIX TESTS
# -----------------------------------------------------------------------------
def test_role_matrix_permitted_and_forbidden():
    o1, o2, inv1 = reset_and_seed_with_sample_workflow()

    tokens = {
        "sales_a": headers("sales_a"),
        "sales_b": headers("sales_b"),
        "production": headers("production"),
        "auditor": headers("auditor"),
        "owner": headers("owner"),
        "admin": headers("admin"),
    }

    # --- A. Reading invoices & dispatches ---
    for role in ("admin", "auditor", "owner"):
        assert client.get("/api/invoices", headers=tokens[role]).status_code == 200
        assert client.get(f"/api/invoices/{inv1}", headers=tokens[role]).status_code == 200
        assert client.get(f"/api/invoices/{inv1}/pdf", headers=tokens[role]).status_code == 200
        assert client.get("/api/dispatches", headers=tokens[role]).status_code == 200
    for role in ("sales_a", "production"):
        assert client.get("/api/invoices", headers=tokens[role]).status_code == 403
        assert client.get(f"/api/invoices/{inv1}", headers=tokens[role]).status_code == 403
        assert client.get(f"/api/invoices/{inv1}/pdf", headers=tokens[role]).status_code == 403
        assert client.get("/api/dispatches", headers=tokens[role]).status_code == 403

    # --- B. Reading inventory, items & BOM ---
    for role in ("admin", "production", "auditor", "owner"):
        r_inv = client.get("/api/inventory", headers=tokens[role])
        assert r_inv.status_code == 200
        assert client.get("/api/inventory/ledger", headers=tokens[role]).status_code == 200
        assert client.get("/api/items", headers=tokens[role]).status_code == 200
        assert client.get("/api/bom", headers=tokens[role]).status_code == 200
        if role == "production":
            assert "avg_rate" not in r_inv.json()[0]
            assert "stock_value" not in r_inv.json()[0]
    assert client.get("/api/inventory", headers=tokens["sales_a"]).status_code == 403
    assert client.get("/api/inventory/ledger", headers=tokens["sales_a"]).status_code == 403
    assert client.get("/api/items", headers=tokens["sales_a"]).status_code == 403
    assert client.get("/api/bom", headers=tokens["sales_a"]).status_code == 403

    # --- C. Reading production history & alerts ---
    for role in ("admin", "production", "auditor", "owner"):
        assert client.get("/api/production/history", headers=tokens[role]).status_code == 200
        assert client.get("/api/production/alerts", headers=tokens[role]).status_code == 200
    assert client.get("/api/production/history", headers=tokens["sales_a"]).status_code == 403
    assert client.get("/api/production/alerts", headers=tokens["sales_a"]).status_code == 403

    # --- D. Downloading sales & financial reports vs operational CSVs ---
    for ep in (
        "/api/reports/sales.csv",
        "/api/reports/gst.csv",
        "/api/reports/receivables.csv",
        "/api/reports/sales.xlsx",
        "/api/reports/monthly.xlsx",
        "/api/reports/monthly",
        "/api/reports/receivables",
        "/api/reports/receivables-ageing",
        "/api/dashboard/owner",
    ):
        for role in ("admin", "auditor", "owner"):
            assert client.get(ep, headers=tokens[role]).status_code == 200, f"{role} failed {ep}"
        for role in ("sales_a", "production"):
            assert client.get(ep, headers=tokens[role]).status_code == 403, f"{role} should be forbidden on {ep}"

    for ep in ("/api/reports/stock.csv", "/api/reports/production.csv", "/api/reports/purchases.csv"):
        for role in ("admin", "production", "auditor", "owner"):
            assert client.get(ep, headers=tokens[role]).status_code == 200
        assert client.get(ep, headers=tokens["sales_a"]).status_code == 403

    # --- E. Accessing customer & supplier information ---
    for role in ("sales_a", "admin", "auditor", "owner"):
        rc = client.get("/api/customers", headers=tokens[role])
        assert rc.status_code == 200
        if role == "sales_a":
            assert "gstin" not in rc.json()[0]
    assert client.get("/api/customers", headers=tokens["production"]).status_code == 403

    for role in ("admin", "production", "auditor", "owner"):
        assert client.get("/api/suppliers", headers=tokens[role]).status_code == 200
        assert client.get("/api/purchases", headers=tokens[role]).status_code == 200
    assert client.get("/api/suppliers", headers=tokens["sales_a"]).status_code == 403
    assert client.get("/api/purchases", headers=tokens["sales_a"]).status_code == 403

    # --- F. Orders isolation (sales_a vs sales_b vs production) ---
    sa_orders = client.get("/api/orders", headers=tokens["sales_a"]).json()
    sb_orders = client.get("/api/orders", headers=tokens["sales_b"]).json()
    assert [o["id"] for o in sa_orders] == [o1]
    assert [o["id"] for o in sb_orders] == [o2]
    assert sa_orders[0]["invoice_no"] is None
    assert client.get("/api/orders", headers=tokens["production"]).status_code == 403

    # Cross-salesman order edit forbidden
    assert client.put(f"/api/orders/{o1}", headers=tokens["sales_b"], json={"quantity": 2}).status_code == 403

    # --- G. Recording payments (admin only write; admin/auditor/owner read) ---
    for role in ("admin", "auditor", "owner"):
        assert client.get("/api/payments", headers=tokens[role]).status_code == 200
    for role in ("sales_a", "production"):
        assert client.get("/api/payments", headers=tokens[role]).status_code == 403
    for role in ("sales_a", "production", "auditor", "owner"):
        assert client.post("/api/payments", headers=tokens[role], json={"invoice_id": inv1, "amount": 10}).status_code == 403
    assert client.post("/api/payments", headers=tokens["admin"], json={"invoice_id": inv1, "amount": 10}).status_code == 200

    # --- H. Approving, rejecting, invoicing, dispatching & cancelling orders (admin only) ---
    for role in ("sales_a", "production", "auditor", "owner"):
        assert client.post(f"/api/orders/{o2}/approve", headers=tokens[role]).status_code == 403
        assert client.post(f"/api/orders/{o2}/reject", headers=tokens[role], json={"reason": "x"}).status_code == 403
        assert client.post(f"/api/orders/{o2}/invoice", headers=tokens[role]).status_code == 403
        assert client.post(f"/api/invoices/{inv1}/dispatch", headers=tokens[role]).status_code == 403
        assert client.post(f"/api/invoices/{inv1}/cancel", headers=tokens[role], json={"reason": "x"}).status_code == 403

    # --- I. Editing masters (admin only) ---
    cust_payload = {"name": "New Shop", "customer_type": "Retailer", "state": "Tamil Nadu"}
    prod_payload = {"sku": "TEST-1", "name": "Test Item", "pack_size": "100g", "price": 20, "gst": 5}
    sup_payload = {"supplier_name": "Test Sup", "state": "Tamil Nadu"}
    item_payload = {"sku": "RM-T", "name": "Test RM", "category": "raw_material", "unit": "kg"}
    bom_payload = {"product_id": 1, "expected_output_packets": 100, "materials": [{"item_id": 1, "quantity_per_batch": 10, "unit": "kg"}]}

    for role in ("sales_a", "production", "auditor", "owner"):
        assert client.post("/api/customers", headers=tokens[role], json=cust_payload).status_code == 403
        assert client.put("/api/customers/1", headers=tokens[role], json=cust_payload).status_code == 403
        assert client.post("/api/products", headers=tokens[role], json=prod_payload).status_code == 403
        assert client.put("/api/products/1", headers=tokens[role], json=prod_payload).status_code == 403
        assert client.post("/api/suppliers", headers=tokens[role], json=sup_payload).status_code == 403
        assert client.put("/api/suppliers/1", headers=tokens[role], json=sup_payload).status_code == 403
        assert client.post("/api/items", headers=tokens[role], json=item_payload).status_code == 403
        assert client.put("/api/items/1", headers=tokens[role], json=item_payload).status_code == 403
        assert client.post("/api/bom", headers=tokens[role], json=bom_payload).status_code == 403
        assert client.put("/api/bom/1", headers=tokens[role], json=bom_payload).status_code == 403

    assert client.post("/api/customers", headers=tokens["admin"], json=cust_payload).status_code == 200
    assert client.post("/api/suppliers", headers=tokens["admin"], json=sup_payload).status_code == 200

    # --- J. Audit log access (admin, auditor, owner only) ---
    for role in ("admin", "auditor", "owner"):
        assert client.get("/api/audit-log", headers=tokens[role]).status_code == 200
    for role in ("sales_a", "production"):
        assert client.get("/api/audit-log", headers=tokens[role]).status_code == 403
