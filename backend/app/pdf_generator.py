"""GST Tax Invoice PDF generator adapted from Repository 2 using ReportLab."""
from __future__ import annotations

import io
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.config import SELLER_ADDRESS, SELLER_GSTIN, SELLER_NAME, SELLER_STATE
from app.finance import cash


def fmt_inr(value) -> str:
    return f"Rs. {cash(value):,.2f}"


def generate_invoice_pdf(invoice, order, customer, product, salesman) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, topMargin=18 * mm, bottomMargin=18 * mm)
    st = getSampleStyleSheet()

    seller_gstin = invoice.seller_gstin or SELLER_GSTIN
    header_rows = [
        [
            Paragraph(
                f"<b>{SELLER_NAME}</b><br/>{SELLER_ADDRESS}<br/>State: {SELLER_STATE}<br/>GSTIN: {seller_gstin}",
                st["Normal"],
            ),
            Paragraph(
                f"<b>TAX INVOICE</b><br/>Invoice No: {invoice.invoice_no}<br/>"
                f"Date: {invoice.invoice_date.isoformat()}<br/>"
                f"Status: {invoice.status.upper()} | Dispatch: {'Dispatched' if invoice.dispatched else 'Pending'}",
                st["Normal"],
            ),
        ],
        [
            Paragraph(
                f"<b>Bill To:</b><br/>{customer.name}<br/>{customer.address or ''}<br/>"
                f"{customer.state}<br/>GSTIN: {customer.gstin or 'Unregistered'}",
                st["Normal"],
            ),
            Paragraph(
                f"<b>Order Ref:</b> #{order.id}<br/>"
                f"<b>Salesman:</b> {salesman.full_name or salesman.username}<br/>"
                f"<b>Place of Supply:</b> {customer.state}",
                st["Normal"],
            ),
        ],
    ]
    header_table = Table(header_rows, colWidths=[85 * mm, 85 * mm])
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (-1, -1), 0.5, colors.grey),
                ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.lightgrey),
                ("PADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )

    items_rows = [
        ["Item", "Pack Size", "HSN", "Qty", "Rate", "Taxable"],
        [
            product.name,
            product.pack_size or "-",
            product.hsn or "-",
            str(order.qty),
            fmt_inr(product.price),
            fmt_inr(invoice.taxable),
        ],
    ]
    items_table = Table(items_rows, colWidths=[58 * mm, 22 * mm, 20 * mm, 18 * mm, 24 * mm, 28 * mm])
    items_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("ALIGN", (3, 1), (-1, -1), "RIGHT"),
                ("PADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    gst_pct = Decimal(str(product.gst))
    half_pct = (gst_pct / Decimal("2")).normalize()
    tax_rows = [["Taxable Value", fmt_inr(invoice.taxable)]]
    if Decimal(str(invoice.cgst)) > 0:
        tax_rows.append([f"CGST @ {half_pct}%", fmt_inr(invoice.cgst)])
        tax_rows.append([f"SGST @ {half_pct}%", fmt_inr(invoice.sgst)])
    if Decimal(str(invoice.igst)) > 0:
        tax_rows.append([f"IGST @ {gst_pct.normalize()}%", fmt_inr(invoice.igst)])

    outstanding = cash(Decimal(str(invoice.total)) - Decimal(str(invoice.paid)))
    tax_rows.append([Paragraph("<b>Invoice Total</b>", st["Normal"]), Paragraph(f"<b>{fmt_inr(invoice.total)}</b>", st["Normal"])])
    tax_rows.append(["Paid", fmt_inr(invoice.paid)])
    tax_rows.append(["Outstanding Balance", fmt_inr(outstanding)])

    tax_table = Table(tax_rows, colWidths=[135 * mm, 35 * mm])
    tax_table.setStyle(
        TableStyle(
            [
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEABOVE", (0, -3), (-1, -3), 1, colors.black),
                ("PADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )

    doc.build(
        [
            header_table,
            Spacer(1, 8 * mm),
            items_table,
            Spacer(1, 6 * mm),
            tax_table,
            Spacer(1, 10 * mm),
            Paragraph("E. &amp; O.E. — Computer-generated GST Tax Invoice.", st["Normal"]),
        ]
    )
    buf.seek(0)
    return buf.getvalue()
