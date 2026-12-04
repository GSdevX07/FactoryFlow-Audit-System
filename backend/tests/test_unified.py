"""Comprehensive unit and end-to-end tests for the unified Order-to-Audit system."""
import os
import sys
from datetime import date
from decimal import Decimal

import pytest

# Use an isolated SQLite database for tests before importing app modules.
TEST_DB_PATH = os.path.join(os.path.dirname(__file__), "unified_test.db").replace(os.sep, "/")
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["JWT_SECRET"] = "test-only-unified-secret"
os.environ["SELLER_STATE"] = "Tamil Nadu"
os.environ["SELLER_GSTIN"] = "33AABCS1429B1ZB"

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from app.config import _normalize_db_url  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.finance import (  # noqa: E402
    convert_qty, convert_rate, gst_split, indian_financial_year, weighted_avg_rate,
)
from app.main import app  # noqa: E402
from app.models import AuditLog, BOMHeader, Movement, Product  # noqa: E402
from app.seed import seed_benchmark_data  # noqa: E402


client = TestClient(app)


def reset_and_seed():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_benchmark_data(db)
    finally:
        db.close()


def auth_headers(username: str) -> dict[str, str]:
    r = client.post("/api/login", json={"username": username, "password": "Demo@123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# -----------------------------------------------------------------------------
# UNIT TESTS (Finance, GST, Weighted Avg, Unit Conversion, FY Sequence)
# -----------------------------------------------------------------------------
def test_gst_calculations():
    assert gst_split(Decimal("7500.00"), Decimal("5"), True) == (
        Decimal("187.50"), Decimal("187.50"), Decimal("0.00")
    )
    assert gst_split(Decimal("7500.00"), Decimal("5"), False) == (
        Decimal("0.00"), Decimal("0.00"), Decimal("375.00")
    )
    # Odd-paise split goes to CGST: 10.01 * 5% = 0.50 -> 0.25/0.25; 10.20 * 5% = 0.51 -> 0.26/0.25
    assert gst_split(Decimal("10.20"), Decimal("5"), True) == (
        Decimal("0.26"), Decimal("0.25"), Decimal("0.00")
    )


def test_weighted_average_cost():
    avg = weighted_avg_rate(Decimal("100"), Decimal("42"), Decimal("60"), Decimal("45"))
    assert avg == Decimal("43.1250")


def test_unit_conversions():
    assert convert_qty(500, "grams", "kg") == Decimal("0.500")
    assert convert_qty(1.5, "kg", "g") == Decimal("1500.000")
    assert convert_qty(10500, "ml", "litre") == Decimal("10.500")
    assert convert_qty(2, "cartons", "packets", packets_per_carton=20) == Decimal("40.000")
    assert convert_rate(Decimal("200"), "carton", "packet", packets_per_carton=20) == Decimal("10.0000")
    assert convert_rate(Decimal("0.045"), "g", "kg") == Decimal("45.0000")
    with pytest.raises(Exception):
        convert_qty(10, "kg", "litre")


def test_indian_financial_year():
    assert indian_financial_year(date(2026, 2, 15)) == "2025-26"
    assert indian_financial_year(date(2026, 4, 1)) == "2026-27"
    assert indian_financial_year(date(2026, 12, 4)) == "2026-27"


def test_supabase_url_normalization():
    assert _normalize_db_url("postgres://u:p@db.xyz.supabase.co:5432/postgres") == (
        "postgresql+psycopg2://u:p@db.xyz.supabase.co:5432/postgres"
    )
    assert _normalize_db_url("postgresql://u:p@aws-0-ap-south-1.pooler.supabase.com:5432/postgres") == (
        "postgresql+psycopg2://u:p@aws-0-ap-south-1.pooler.supabase.com:5432/postgres"
    )
    assert _normalize_db_url("postgresql://u:p@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?pgbouncer=true&sslmode=require") == (
        "postgresql+psycopg2://u:p@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require"
    )


# -----------------------------------------------------------------------------
# END-TO-END UNIFIED WORKFLOW & BENCHMARK SCENARIO
# -----------------------------------------------------------------------------
def test_full_benchmark_and_role_restrictions():
    reset_and_seed()
    admin = auth_headers("admin")
    sales_a = auth_headers("sales_a")
    sales_b = auth_headers("sales_b")
    production = auth_headers("production")
    auditor = auth_headers("auditor")
    owner = auth_headers("owner")

    assert client.get("/api/health").json() == {"status": "ok", "database": "connected"}
    assert client.get("/api/me", headers=auditor).json()["role"] == "auditor"
    assert client.get("/api/config/company", headers=admin).json()["seller_gstin"] == "33AABCS1429B1ZB"

    # -------------------------------------------------------------------------
    # 0. STRICT ROLE RESTRICTIONS (Owner must NOT bypass non-owner permissions!)
    # -------------------------------------------------------------------------
    purchase_body = {
        "supplier_id": 1, "item_id": 1, "quantity": 60, "unit": "kg",
        "unit_rate": 45, "reference_no": "PUR-BENCH-001",
    }
    assert client.post("/api/purchases", headers=auditor, json=purchase_body).status_code == 403
    assert client.post("/api/purchases", headers=sales_a, json=purchase_body).status_code == 403
    assert client.post("/api/purchases", headers=owner, json=purchase_body).status_code == 403
    assert client.post("/api/orders", headers=owner, json={"customer_id": 1, "product_id": 1, "quantity": 5}).status_code == 403
    assert client.post("/api/orders", headers=auditor, json={"customer_id": 1, "product_id": 1, "quantity": 5}).status_code == 403

    # -------------------------------------------------------------------------
    # 1. PURCHASE: 60 kg flour @ Rs 45/kg -> Flour 160 kg, avg rate Rs 43.125/kg
    # -------------------------------------------------------------------------
    p = client.post("/api/purchases", headers=admin, json=purchase_body)
    assert p.status_code == 200, p.text
    assert p.json()["new_balance"] == 160.0
    assert p.json()["new_avg_rate"] == 43.125
    assert p.json()["line_total"] == 2700.0
    assert client.post("/api/purchases", headers=admin, json=purchase_body).status_code == 409
    pur_list = client.get("/api/purchases", headers=production).json()
    assert pur_list[0]["recorded_by"] == "Factory Admin"

    # -------------------------------------------------------------------------
    # 2. PRODUCTION VALIDATIONS (rollback on insufficient stock + pouch reconciliation)
    # -------------------------------------------------------------------------
    invalid_stock_run = {
        "bom_id": 1, "good_packets": 188, "damaged_pouches": 6, "cartons_used": 9,
        "labour": 1200, "utilities": 600,
        "actual_consumption": {"1": 999, "2": 10.5, "3": 1.2, "4": 194, "5": 9},
    }
    assert client.post("/api/production/execute", headers=production, json=invalid_stock_run).status_code == 409
    assert client.get("/api/production/history", headers=admin).json() == []

    # Damaged pouch reconciliation failure: 188 + 6 != 188
    unreconciled_run = {
        "bom_id": 1, "good_packets": 188, "damaged_pouches": 6, "cartons_used": 9,
        "actual_consumption": {"1": 40, "2": 10.5, "3": 1.2, "4": 188, "5": 9},
    }
    assert client.post("/api/production/execute", headers=production, json=unreconciled_run).status_code == 422

    # -------------------------------------------------------------------------
    # 3. BENCHMARK PRODUCTION RUN (Murukku 200g) + COSTING
    # -------------------------------------------------------------------------
    run_body = {
        "bom_id": 1,
        "good_packets": 188,
        "damaged_pouches": 6,
        "cartons_used": 9,
        "labour": 1200,
        "utilities": 600,
        "actual_consumption": {"1": 40, "2": 10.5, "3": 1.2, "4": 194, "5": 9},
    }
    run_res = client.post("/api/production/execute", headers=production, json=run_body)
    assert run_res.status_code == 200, run_res.text
    rd = run_res.json()
    assert rd["expected_output"] == 200  # derived strictly from BOM
    assert rd["good_output"] == 188
    assert rd["yield_variance_percent"] == -6.0
    assert rd["oil_variance_percent"] == 5.0
    assert rd["material_cost"] == 4055.0
    assert rd["total_cost"] == 5855.0
    assert rd["cost_per_packet"] == 31.14
    assert rd["finished_goods_balance"] == 238.0
    assert len(rd["alerts"]) == 3  # yield -6%, oil +5%, carton -10%
    assert any("yield variance -6.0%" in a for a in rd["alerts"])
    assert any("Cooking oil: consumption variance +5.0%" in a for a in rd["alerts"])

    # Update overhead via /api/production/cost and verify total/cost_per_packet updates
    cost_upd = client.post("/api/production/cost", headers=production, json={"run_id": rd["run_id"], "labour": 1200, "utilities": 600})
    assert cost_upd.status_code == 200 and cost_upd.json()["cost_per_packet"] == 31.14

    # Owner cannot execute production
    assert client.post("/api/production/execute", headers=owner, json=run_body).status_code == 403

    # -------------------------------------------------------------------------
    # 4. MULTI-PRODUCT & UNIT CONVERSION CHECK (Mixture 200g, BOM #2)
    # -------------------------------------------------------------------------
    # Mixture BOM lines: Gram flour (id=6, 32 kg), Oil (id=2, 9 L), Spice (id=3, 1.5 kg), Pouch (id=4, 200), Carton (id=5, 10)
    mix_run = {
        "bom_id": 2,
        "good_packets": 200,
        "damaged_pouches": 0,
        "cartons_used": 10,
        "labour": 1000,
        "utilities": 500,
        "actual_consumption": {
            "6": {"quantity": 32000, "unit": "g"},      # 32 kg via unit conversion
            "2": {"quantity": 9000, "unit": "ml"},      # 9 L via unit conversion
            "3": {"quantity": 1500, "unit": "g"},       # 1.5 kg via unit conversion
            "4": 200,
            "5": {"quantity": 10, "unit": "carton"},    # Carton item: 10 carton == 10 piece (NOT 200!)
        },
    }
    mix_res = client.post("/api/production/execute", headers=production, json=mix_run)
    assert mix_res.status_code == 200, mix_res.text
    # Mixture FG started at 20 + 200 = 220; Murukku FG must remain untouched at 238!
    assert mix_res.json()["finished_goods_balance"] == 220.0
    prods = {p["name"]: p["finished_stock"] for p in client.get("/api/products", headers=admin).json()}
    assert prods["Murukku 200g"] == 238.0
    assert prods["Mixture 200g"] == 220.0

    # -------------------------------------------------------------------------
    # 5. ORDER A (Retailer A, TN, 150 pkts) -> EDIT -> APPROVE -> SEPARATE INVOICE -> PDF -> DISPATCH
    # -------------------------------------------------------------------------
    order_a = client.post("/api/orders", headers=sales_a, json={"customer_id": 1, "product_id": 1, "quantity": 140})
    assert order_a.status_code == 200, order_a.text
    oa_id = order_a.json()["id"]

    # Admin edits order A qty from 140 -> 150 before approval
    edit_res = client.put(f"/api/orders/{oa_id}", headers=admin, json={"quantity": 150})
    assert edit_res.status_code == 200 and edit_res.json()["quantity"] == 150

    app_a = client.post(f"/api/orders/{oa_id}/approve", headers=admin)
    assert app_a.status_code == 200 and app_a.json()["status"] == "approved"

    # Owner & salesman cannot approve or invoice
    assert client.post(f"/api/orders/{oa_id}/invoice", headers=owner).status_code == 403
    assert client.post(f"/api/orders/{oa_id}/invoice", headers=sales_a).status_code == 403

    inv_res = client.post(f"/api/orders/{oa_id}/invoice", headers=admin)
    assert inv_res.status_code == 200, inv_res.text
    inv = inv_res.json()
    assert inv["invoice_no"].startswith("INV-") and inv["invoice_no"].endswith("-0001")
    assert (inv["taxable"], inv["cgst"], inv["sgst"], inv["igst"], inv["total"]) == (7500.0, 187.5, 187.5, 0.0, 7875.0)
    assert inv["dispatched"] is False

    # Stock MUST NOT be deducted on invoicing (separate dispatch!)
    prods_before_disp = {p["name"]: p["finished_stock"] for p in client.get("/api/products", headers=admin).json()}
    assert prods_before_disp["Murukku 200g"] == 238.0

    # PDF generation works
    pdf_r = client.get(f"/api/invoices/{inv['invoice_id']}/pdf", headers=auditor)
    assert pdf_r.status_code == 200
    assert "application/pdf" in pdf_r.headers["content-type"]
    assert pdf_r.content[:4] == b"%PDF"

    # Separate dispatch deducts Murukku FG: 238 - 150 = 88
    disp_r = client.post(f"/api/invoices/{inv['invoice_id']}/dispatch", headers=admin)
    assert disp_r.status_code == 200, disp_r.text
    assert disp_r.json()["remaining_finished_stock"] == 88.0
    assert client.post(f"/api/invoices/{inv['invoice_id']}/dispatch", headers=admin).status_code == 409

    # -------------------------------------------------------------------------
    # 6. PAYMENT & OVERPAYMENT PREVENTION
    # -------------------------------------------------------------------------
    pay_r = client.post("/api/payments", headers=admin, json={"invoice_id": inv["invoice_id"], "amount": 4000, "method": "Bank"})
    assert pay_r.status_code == 200, pay_r.text
    assert pay_r.json()["outstanding"] == 3875.0
    # Overpayment rejected
    assert client.post("/api/payments", headers=admin, json={"invoice_id": inv["invoice_id"], "amount": 5000}).status_code == 400
    # Auditor & Owner cannot record payments
    assert client.post("/api/payments", headers=auditor, json={"invoice_id": inv["invoice_id"], "amount": 100}).status_code == 403
    assert client.post("/api/payments", headers=owner, json={"invoice_id": inv["invoice_id"], "amount": 100}).status_code == 403

    # -------------------------------------------------------------------------
    # 7. ORDER B (Distributor B, KA, 120 pkts) -> SHORTAGE 32
    # -------------------------------------------------------------------------
    order_b = client.post("/api/orders", headers=sales_b, json={"customer_id": 2, "product_id": 1, "quantity": 120})
    assert order_b.status_code == 200, order_b.text
    ob_id = order_b.json()["id"]
    assert order_b.json()["status"] == "stock_shortage"
    assert order_b.json()["shortage"] == 32
    app_b = client.post(f"/api/orders/{ob_id}/approve", headers=admin)
    assert app_b.status_code == 200 and app_b.json()["status"] == "stock_shortage" and app_b.json()["shortage"] == 32
    assert client.post(f"/api/orders/{ob_id}/invoice", headers=admin).status_code == 400

    # Salesman A sees only Order A; Salesman B sees only Order B
    assert [x["id"] for x in client.get("/api/orders", headers=sales_a).json()] == [oa_id]
    assert [x["id"] for x in client.get("/api/orders", headers=sales_b).json()] == [ob_id]

    # Reject Order B
    rej_b = client.post(f"/api/orders/{ob_id}/reject", headers=admin, json={"reason": "Insufficient stock"})
    assert rej_b.status_code == 200 and rej_b.json()["status"] == "rejected"

    # -------------------------------------------------------------------------
    # 8. INTERSTATE IGST + CREDIT NOTE CANCELLATION RESTORES STOCK
    # -------------------------------------------------------------------------
    order_c = client.post("/api/orders", headers=sales_b, json={"customer_id": 2, "product_id": 1, "quantity": 10})
    oc_id = order_c.json()["id"]
    assert client.post(f"/api/orders/{oc_id}/approve", headers=admin).json()["status"] == "approved"
    inv_c = client.post(f"/api/orders/{oc_id}/invoice", headers=admin).json()
    assert inv_c["igst"] == 25.0 and inv_c["cgst"] == 0.0 and inv_c["sgst"] == 0.0
    disp_c = client.post(f"/api/invoices/{inv_c['invoice_id']}/dispatch", headers=admin).json()
    assert disp_c["remaining_finished_stock"] == 78.0
    # Cancel via credit note -> returns 10 pkts -> Murukku FG back to 88.0!
    cn_r = client.post(f"/api/invoices/{inv_c['invoice_id']}/cancel", headers=admin, json={"reason": "Customer cancelled"})
    assert cn_r.status_code == 200, cn_r.text
    assert cn_r.json()["stock_returned"] is True
    assert cn_r.json()["finished_stock_balance"] == 88.0

    # -------------------------------------------------------------------------
    # 9. INVENTORY BALANCES, OWNER DASHBOARD, AGEING, MONTHLY REPORTS, EXPORTS & AUDIT
    # -------------------------------------------------------------------------
    inv_items = {x["name"]: x["balance"] for x in client.get("/api/inventory", headers=admin).json()}
    # Flour: 100 + 60 - 40 = 120; Oil: 30 - 10.5 - 9 = 10.5; Spice: 5 - 1.2 - 1.5 = 2.3
    assert inv_items["Flour"] == 120.0
    assert inv_items["Cooking oil"] == 10.5
    assert inv_items["Salt and spice mix"] == 2.3
    assert inv_items["200g pouch"] == 106.0  # 500 - 194 - 200
    assert inv_items["Carton (20 packets)"] == 11.0  # 30 - 9 - 10
    assert inv_items["Murukku 200g finished goods"] == 88.0
    assert inv_items["Mixture 200g finished goods"] == 220.0

    # Owner Dashboard & Customer-wise Ageing
    ow = client.get("/api/dashboard/owner", headers=owner)
    assert ow.status_code == 200, ow.text
    ow_data = ow.json()
    assert ow_data["kpis"]["total_outstanding"] == 3875.0
    assert len(ow_data["variance_alerts"]) >= 2

    ageing = client.get("/api/reports/receivables-ageing", headers=auditor).json()
    assert ageing["by_customer"][0]["customer_name"] == "Retailer A"
    assert ageing["by_customer"][0]["bucket_0_30"] == 3875.0

    # Monthly report & all CSV/XLSX exports
    assert client.get("/api/reports/monthly", headers=auditor).status_code == 200
    for ep in [
        "/api/reports/sales.csv",
        "/api/reports/gst.csv",
        "/api/reports/purchases.csv",
        "/api/reports/stock.csv",
        "/api/reports/production.csv",
        "/api/reports/receivables.csv",
        "/api/reports/sales.xlsx",
        "/api/reports/monthly.xlsx",
    ]:
        resp = client.get(ep, headers=auditor)
        assert resp.status_code == 200, f"{ep} failed: {resp.text}"

    # Audit log completeness
    logs = client.get("/api/audit-log", headers=auditor).json()
    actions = {(l["entity_type"], l["action"]) for l in logs}
    assert ("purchase", "received") in actions
    assert ("production_run", "completed") in actions
    assert ("order", "edited") in actions
    assert ("order", "approved") in actions
    assert ("invoice", "created") in actions
    assert ("dispatch", "dispatched") in actions
    assert ("payment", "received") in actions
    assert ("invoice", "cancelled") in actions


def test_masters_dynamic_bom_and_transactional_audit():
    reset_and_seed()
    admin = auth_headers("admin")
    production = auth_headers("production")
    sales_a = auth_headers("sales_a")

    # 1. Purchase with unit conversion (5000 g @ Rs 0.05/g -> 5 kg @ Rs 50/kg)
    pur = client.post(
        "/api/purchases",
        headers=admin,
        json={
            "supplier_id": 2,
            "item_id": 3,  # Salt and spice mix: opening 5 kg @ Rs 200
            "quantity": 5000,
            "unit": "g",
            "unit_rate": 0.05,
            "reference_no": "PUR-UNIT-001",
        },
    )
    assert pur.status_code == 200, pur.text
    assert pur.json()["quantity_received"] == 5.0
    assert pur.json()["new_balance"] == 10.0
    assert pur.json()["new_avg_rate"] == 125.0  # (5*200 + 5*50)/10 = 125

    # 2. Failed production must NOT leave partial audit or movement entries
    db = SessionLocal()
    before_audit = db.query(AuditLog).count()
    before_mov = db.query(Movement).count()
    db.close()

    fail_run = client.post(
        "/api/production/execute",
        headers=production,
        json={
            "bom_id": 1,
            "good_packets": 100,
            "damaged_pouches": 0,
            "actual_consumption": {"1": 9999, "2": 10, "3": 1, "4": 100, "5": 5},
        },
    )
    assert fail_run.status_code == 409
    db = SessionLocal()
    assert db.query(AuditLog).count() == before_audit
    assert db.query(Movement).count() == before_mov
    db.close()

    # 3. Create new product, customer, supplier, item, and dynamic BOM -> produce -> sell
    new_cust = client.post(
        "/api/customers",
        headers=admin,
        json={"name": "Madurai Mart", "customer_type": "Retailer", "state": "Tamil Nadu"},
    )
    assert new_cust.status_code == 200
    new_prod = client.post(
        "/api/products",
        headers=admin,
        json={"sku": "SEV-100", "name": "Kara Sev 100g", "pack_size": "100g", "price": 30, "gst": 5, "opening_stock": 0},
    )
    assert new_prod.status_code == 200
    pid = new_prod.json()["id"]
    new_bom = client.post(
        "/api/bom",
        headers=admin,
        json={
            "product_id": pid,
            "expected_output_packets": 100,
            "materials": [
                {"item_id": 6, "quantity_per_batch": 15, "unit": "kg"},
                {"item_id": 2, "quantity_per_batch": 4, "unit": "litre"},
                {"item_id": 4, "quantity_per_batch": 100, "unit": "piece"},
            ],
        },
    )
    assert new_bom.status_code == 200
    bid = new_bom.json()["bom_id"]

    run_new = client.post(
        "/api/production/execute",
        headers=production,
        json={
            "bom_id": bid,
            "good_packets": 95,
            "damaged_pouches": 5,
            "labour": 400,
            "utilities": 200,
            "actual_consumption": {"6": 15, "2": 4, "4": 100},
        },
    )
    assert run_new.status_code == 200, run_new.text
    assert run_new.json()["finished_goods_balance"] == 95.0

    # Place order for Kara Sev 100g and verify FG stock isolation
    ord_new = client.post(
        "/api/orders",
        headers=sales_a,
        json={"customer_id": new_cust.json()["id"], "product_id": pid, "quantity": 40},
    )
    assert ord_new.status_code == 200 and ord_new.json()["status"] == "submitted"
    assert client.post(f"/api/orders/{ord_new.json()['id']}/approve", headers=admin).json()["status"] == "approved"
    inv_new = client.post(f"/api/orders/{ord_new.json()['id']}/invoice", headers=admin).json()
    disp_new = client.post(f"/api/invoices/{inv_new['invoice_id']}/dispatch", headers=admin).json()
    assert disp_new["remaining_finished_stock"] == 55.0

