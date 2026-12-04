"""Idempotent benchmark seed data combining Repo 1 & Repo 2 master data and opening valuation."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import hash_password
from app.models import (
    BOMHeader, BOMLine, Customer, GSTRate, Item, Movement, Product, Supplier, User,
)


def seed_benchmark_data(db: Session) -> bool:
    """Seed users, masters, opening stock (with weighted-avg rates), and BOMs if DB is empty."""
    if db.scalar(select(User.id).limit(1)) is not None:
        return False

    users = [
        User(username="admin", password_hash=hash_password("Demo@123"), full_name="Factory Admin", role="admin"),
        User(username="sales_a", password_hash=hash_password("Demo@123"), full_name="Salesman A", role="salesman"),
        User(username="sales_b", password_hash=hash_password("Demo@123"), full_name="Salesman B", role="salesman"),
        User(username="production", password_hash=hash_password("Demo@123"), full_name="Production Supervisor", role="production"),
        User(username="auditor", password_hash=hash_password("Demo@123"), full_name="Accountant / Auditor", role="auditor"),
        User(username="owner", password_hash=hash_password("Demo@123"), full_name="Factory Owner", role="owner"),
    ]
    db.add_all(users)

    customers = [
        Customer(name="Retailer A", customer_type="Retailer", state="Tamil Nadu", gstin="", address="12, Main Road, Trichy, Tamil Nadu", phone="9876500001"),
        Customer(name="Distributor B", customer_type="Distributor", state="Karnataka", gstin="29ABCDE1234F1Z5", address="45, MG Road, Bengaluru, Karnataka", phone="9876500002"),
    ]
    db.add_all(customers)

    suppliers = [
        Supplier(supplier_name="Sri Lakshmi Flour Mills", state="Tamil Nadu", gstin="33AAAPL1234M1Z5", phone="9843000001"),
        Supplier(supplier_name="Kovai Oil Traders", state="Tamil Nadu", gstin="", phone="9843000002"),
    ]
    db.add_all(suppliers)

    db.add(GSTRate(description="Namkeen / Savouries (HSN 1905)", rate_percent=Decimal("5.00"), effective_from=date(2025, 4, 1)))

    # Raw materials & packaging with opening weighted-average rates (from Repo 2)
    rm_specs = [
        ("RM-FLOUR", "Flour", "raw_material", "kg", Decimal("42.0000"), Decimal("100.000")),
        ("RM-OIL", "Cooking oil", "raw_material", "litre", Decimal("140.0000"), Decimal("30.000")),
        ("RM-SPICE", "Salt and spice mix", "raw_material", "kg", Decimal("200.0000"), Decimal("5.000")),
        ("RM-POUCH", "200g pouch", "packaging", "piece", Decimal("2.5000"), Decimal("500.000")),
        ("RM-CARTON", "Carton (20 packets)", "packaging", "piece", Decimal("15.0000"), Decimal("30.000")),
        ("RM-GRAM", "Gram flour (besan)", "raw_material", "kg", Decimal("75.0000"), Decimal("50.000")),
        ("RM-BANANA", "Raw banana", "raw_material", "kg", Decimal("35.0000"), Decimal("60.000")),
        ("RM-POUCH-150", "150g pouch", "packaging", "piece", Decimal("2.2000"), Decimal("300.000")),
    ]
    items_by_sku: dict[str, Item] = {}
    opening_map: dict[str, Decimal] = {}
    for sku, name, cat, unit, avg_r, opening in rm_specs:
        item = Item(sku=sku, name=name, category=cat, unit=unit, avg_rate=avg_r, packets_per_carton=20)
        db.add(item)
        items_by_sku[sku] = item
        opening_map[sku] = opening

    # Finished goods items (one dedicated FG Item per product & pack size!)
    fg_specs = [
        ("FG-MUR-200", "Murukku 200g finished goods", Decimal("50.000")),
        ("FG-MIX-200", "Mixture 200g finished goods", Decimal("20.000")),
        ("FG-CHP-150", "Banana Chips 150g finished goods", Decimal("15.000")),
    ]
    fg_by_sku: dict[str, Item] = {}
    for sku, name, opening in fg_specs:
        fg_item = Item(sku=sku, name=name, category="finished_goods", unit="packet", avg_rate=Decimal("0.0000"), packets_per_carton=20)
        db.add(fg_item)
        fg_by_sku[sku] = fg_item
        opening_map[sku] = opening

    db.flush()

    for sku, item in {**items_by_sku, **fg_by_sku}.items():
        bal = opening_map[sku]
        if bal > 0:
            db.add(Movement(
                item_id=item.id,
                delta=bal,
                source="opening_stock",
                created_at=datetime.utcnow(),
                reference_type="opening",
                reference_id=None,
                notes="Benchmark opening balance",
            ))

    # Products linked to their respective finished-goods Item
    products = [
        Product(sku="MUR-200", name="Murukku 200g", pack_size="200g", packets_per_carton=20, price=Decimal("50.00"), gst=Decimal("5.00"), hsn="1905", finished_item_id=fg_by_sku["FG-MUR-200"].id),
        Product(sku="MIX-200", name="Mixture 200g", pack_size="200g", packets_per_carton=20, price=Decimal("45.00"), gst=Decimal("5.00"), hsn="1905", finished_item_id=fg_by_sku["FG-MIX-200"].id),
        Product(sku="CHP-150", name="Banana Chips 150g", pack_size="150g", packets_per_carton=20, price=Decimal("40.00"), gst=Decimal("5.00"), hsn="1905", finished_item_id=fg_by_sku["FG-CHP-150"].id),
    ]
    db.add_all(products)
    db.flush()

    # BOM 1: Murukku 200g (benchmark BOM)
    bom1 = BOMHeader(product_id=products[0].id, product_name=products[0].name, batch_size_packets=1, expected_output_packets=200)
    bom2 = BOMHeader(product_id=products[1].id, product_name=products[1].name, batch_size_packets=1, expected_output_packets=200)
    bom3 = BOMHeader(product_id=products[2].id, product_name=products[2].name, batch_size_packets=1, expected_output_packets=150)
    db.add_all([bom1, bom2, bom3])
    db.flush()

    bom_lines_data = [
        (bom1.bom_id, [
            ("RM-FLOUR", Decimal("40.000")),
            ("RM-OIL", Decimal("10.000")),
            ("RM-SPICE", Decimal("1.200")),
            ("RM-POUCH", Decimal("200.000")),
            ("RM-CARTON", Decimal("10.000")),
        ]),
        (bom2.bom_id, [
            ("RM-GRAM", Decimal("32.000")),
            ("RM-OIL", Decimal("9.000")),
            ("RM-SPICE", Decimal("1.500")),
            ("RM-POUCH", Decimal("200.000")),
            ("RM-CARTON", Decimal("10.000")),
        ]),
        (bom3.bom_id, [
            ("RM-BANANA", Decimal("35.000")),
            ("RM-OIL", Decimal("8.000")),
            ("RM-SPICE", Decimal("0.800")),
            ("RM-POUCH-150", Decimal("150.000")),
            ("RM-CARTON", Decimal("8.000")),
        ]),
    ]
    for bom_id, lines in bom_lines_data:
        for sku, q in lines:
            it = items_by_sku[sku]
            db.add(BOMLine(bom_id=bom_id, item_id=it.id, item_name=it.name, quantity_per_batch=q, unit=it.unit))

    db.commit()
    return True


def seed_users_only(db: Session) -> bool:
    """Seed only the 6 demo user accounts (for starting completely from scratch in the UI)."""
    if db.scalar(select(User.id).limit(1)) is not None:
        return False
    users = [
        User(username="admin", password_hash=hash_password("Demo@123"), full_name="Factory Admin", role="admin"),
        User(username="sales_a", password_hash=hash_password("Demo@123"), full_name="Salesman A", role="salesman"),
        User(username="sales_b", password_hash=hash_password("Demo@123"), full_name="Salesman B", role="salesman"),
        User(username="production", password_hash=hash_password("Demo@123"), full_name="Production Supervisor", role="production"),
        User(username="auditor", password_hash=hash_password("Demo@123"), full_name="Accountant / Auditor", role="auditor"),
        User(username="owner", password_hash=hash_password("Demo@123"), full_name="Factory Owner", role="owner"),
    ]
    db.add_all(users)
    db.commit()
    return True


def reset_database(mode: str = "benchmark") -> None:
    """Wipe all tables cleanly and re-seed either 'benchmark' or 'empty-masters' (users-only)."""
    from sqlalchemy import text
    from app.database import SessionLocal, engine, init_db

    init_db()
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.execute(text(
                "TRUNCATE TABLE audit_log, payments, dispatches, credit_notes, invoices, "
                "orders, costs, production_consumption, runs, purchases, bom_lines, "
                "bom_headers, gst_rates, suppliers, movements, products, items, customers, users "
                "RESTART IDENTITY CASCADE"
            ))
    else:
        from app.database import Base
        Base.metadata.drop_all(bind=engine)
        Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        if mode == "empty-masters":
            seed_users_only(db)
        else:
            seed_benchmark_data(db)
    finally:
        db.close()


if __name__ == "__main__":
    import sys

    if "--empty-masters" in sys.argv:
        reset_database("empty-masters")
        print("Reset complete: users-only (empty catalog/masters).")
    elif "--benchmark" in sys.argv:
        reset_database("benchmark")
        print("Reset complete: full benchmark dataset restored.")
    else:
        print("Usage: python -m app.seed [--empty-masters | --benchmark]")
