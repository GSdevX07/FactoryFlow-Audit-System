"""Exact decimal finance, GST, weighted-average costing, FY numbering, and unit conversions."""
from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Tuple

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session


UNIT_ALIASES = {
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "g": "g", "gm": "g", "gms": "g", "gram": "g", "grams": "g",
    "l": "litre", "litre": "litre", "litres": "litre", "liter": "litre", "liters": "litre",
    "ml": "ml", "millilitre": "ml", "millilitres": "ml", "milliliter": "ml", "milliliters": "ml",
    "pc": "piece", "pcs": "piece", "piece": "piece", "pieces": "piece",
    "pkt": "packet", "pkts": "packet", "packet": "packet", "packets": "packet",
    "ctn": "carton", "ctns": "carton", "carton": "carton", "cartons": "carton",
}

MASS_FACTORS = {"g": Decimal("1"), "kg": Decimal("1000")}
VOL_FACTORS = {"ml": Decimal("1"), "litre": Decimal("1000")}
COUNT_UNITS = {"piece", "packet", "carton"}


def cash(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def qty(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


def rate4(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


def paise_to_rs(paise: int) -> Decimal:
    return (Decimal(int(paise)) / Decimal(100)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def rs_to_paise(amount) -> int:
    return int((Decimal(str(amount)) * Decimal(100)).to_integral_value(rounding=ROUND_HALF_UP))


def normalize_unit(unit: str) -> str:
    key = (unit or "").strip().lower()
    if key not in UNIT_ALIASES:
        raise HTTPException(status_code=422, detail=f"Unsupported unit '{unit}'")
    return UNIT_ALIASES[key]


def unit_conversion_factor(from_unit: str, to_unit: str, packets_per_carton: int = 20) -> Decimal:
    """Return multiplier M such that qty_in_to_unit = qty_in_from_unit * M."""
    src = normalize_unit(from_unit)
    dst = normalize_unit(to_unit)
    if src == dst:
        return Decimal("1")
    if src in MASS_FACTORS and dst in MASS_FACTORS:
        return MASS_FACTORS[src] / MASS_FACTORS[dst]
    if src in VOL_FACTORS and dst in VOL_FACTORS:
        return VOL_FACTORS[src] / VOL_FACTORS[dst]
    if src in COUNT_UNITS and dst in COUNT_UNITS:
        ppc = Decimal(max(1, int(packets_per_carton or 20)))
        to_packets = {
            "piece": Decimal("1"),
            "packet": Decimal("1"),
            "carton": ppc,
        }
        return to_packets[src] / to_packets[dst]
    raise HTTPException(
        status_code=422,
        detail=f"Incompatible unit conversion from '{from_unit}' to '{to_unit}'",
    )


def convert_qty(value, from_unit: str, to_unit: str, packets_per_carton: int = 20) -> Decimal:
    factor = unit_conversion_factor(from_unit, to_unit, packets_per_carton)
    return qty(Decimal(str(value)) * factor)


def convert_rate(rate_per_from_unit, from_unit: str, to_unit: str, packets_per_carton: int = 20) -> Decimal:
    """Convert unit price from Rs/from_unit to Rs/to_unit."""
    factor = unit_conversion_factor(from_unit, to_unit, packets_per_carton)
    return rate4(Decimal(str(rate_per_from_unit)) / factor)


def is_carton_item(item_name: str, base_unit: str) -> bool:
    return base_unit == "carton" or "carton" in (item_name or "").lower()


def convert_item_qty(value, from_unit: str, item) -> Decimal:
    """Convert qty for a specific inventory item (carton items treat piece == carton 1:1)."""
    src = normalize_unit(from_unit)
    dst = normalize_unit(item.unit)
    if is_carton_item(item.name, dst):
        if src in ("piece", "carton") and dst in ("piece", "carton"):
            return qty(Decimal(str(value)))
    return convert_qty(value, src, dst, item.packets_per_carton)


def convert_item_rate(rate_per_from_unit, from_unit: str, item) -> Decimal:
    """Convert unit rate for a specific inventory item (carton items treat piece == carton 1:1)."""
    src = normalize_unit(from_unit)
    dst = normalize_unit(item.unit)
    if is_carton_item(item.name, dst):
        if src in ("piece", "carton") and dst in ("piece", "carton"):
            return rate4(rate_per_from_unit)
    return convert_rate(rate_per_from_unit, src, dst, item.packets_per_carton)


def gst_split(taxable: Decimal, rate_pct: Decimal, intra_state: bool) -> Tuple[Decimal, Decimal, Decimal]:
    """Return (cgst, sgst, igst) in Rupees (2dp), using integer-paise half-up rounding.
    Odd paise in intra-state split goes to CGST (matching Repository 2)."""
    taxable_paise = rs_to_paise(taxable)
    rate = Decimal(str(rate_pct))
    total_tax_paise = int(
        (Decimal(taxable_paise) * rate / Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    )
    if intra_state:
        cgst_p = (total_tax_paise + 1) // 2
        sgst_p = total_tax_paise - cgst_p
        return paise_to_rs(cgst_p), paise_to_rs(sgst_p), Decimal("0.00")
    return Decimal("0.00"), Decimal("0.00"), paise_to_rs(total_tax_paise)


def weighted_avg_rate(old_qty: Decimal, old_rate: Decimal, new_qty: Decimal, new_rate: Decimal) -> Decimal:
    """Weighted-average valuation rate per base unit (4 decimal places)."""
    old_q = Decimal(str(old_qty))
    new_q = Decimal(str(new_qty))
    if old_q <= 0 or (old_q + new_q) <= 0:
        return rate4(new_rate)
    numerator = old_q * Decimal(str(old_rate)) + new_q * Decimal(str(new_rate))
    return rate4(numerator / (old_q + new_q))


def indian_financial_year(doc_date: date) -> str:
    """Return Indian FY label like '2026-27' (Apr 1 - Mar 31)."""
    if doc_date.month >= 4:
        return f"{doc_date.year}-{(doc_date.year + 1) % 100:02d}"
    return f"{doc_date.year - 1}-{doc_date.year % 100:02d}"


def next_fy_sequence(db: Session, column, prefix: str, doc_date: date) -> str:
    """Generate sequential FY document numbers like INV-2026-27-0001."""
    fy = indian_financial_year(doc_date)
    head = f"{prefix}-{fy}-"
    existing = db.scalars(select(column).where(column.like(f"{head}%"))).all()
    max_seq = 0
    for code in existing:
        try:
            seq = int(str(code).rsplit("-", 1)[-1])
            if seq > max_seq:
                max_seq = seq
        except (ValueError, IndexError):
            continue
    return f"{head}{max_seq + 1:04d}"
