import hashlib
import io
import zipfile
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from bson import ObjectId
from docx import Document
from fastapi.testclient import TestClient

from app.main import app
from app.services import document_service
from app.services.document_service import (
    PdfConversionUnavailableError,
    build_bill_merge_context,
    convert_docx_bytes_to_pdf,
    generate_standalone_receipt_docx,
    render_bill_docx_from_template,
)
from app.utils.amount_in_words import amount_in_words

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "Invoice Bill Format_Final.docx"


def _synthetic_bill_flat_resident():
    flat_id = ObjectId()
    res_id = ObjectId()
    bill_id = ObjectId()
    flat = {
        "_id": flat_id,
        "flat_number": "Z-901",
        "area_label": "Flat No.: - Z/901",
        "unit_area_sqft": Decimal("650.00"),
    }
    resident = {
        "_id": res_id,
        "flat_id": flat_id,
        "full_name": "SYNTHETIC RESIDENT ONE",
    }
    total_payable = Decimal("1930.00")
    bill = {
        "_id": bill_id,
        "bill_number": "2701901",
        "flat_id": flat_id,
        "resident_id": res_id,
        "bill_month_label": "January 27",
        "bill_date": datetime(2027, 1, 1, tzinfo=timezone.utc),
        "line_items": [
            {"code": "maintenance_charges", "description": "Maintenance Charges", "amount": Decimal("750.00")},
            {"code": "sinking_fund", "description": "Sinking Fund", "amount": Decimal("130.00")},
            {"code": "general_fund", "description": "General Fund", "amount": Decimal("50.00")},
        ],
        "previous_outstanding_principal": Decimal("1000.00"),
        "current_charges": Decimal("930.00"),
        "accumulated_interest": Decimal("0.00"),
        "total_payable": total_payable,
        "paid_amount": Decimal("500.00"),
        "balance_due": Decimal("1430.00"),
        "amount_in_words": amount_in_words(total_payable),
    }
    return bill, flat, resident


def test_word_mergefield_mapping_and_template_preservation():
    orig_hash = hashlib.sha256(TEMPLATE_PATH.read_bytes()).hexdigest()
    bill, flat, resident = _synthetic_bill_flat_resident()
    ctx = build_bill_merge_context(bill, flat, resident)

    assert ctx["Grand_Total"] == "1930.00"
    assert ctx["Amount_in_Words"] == "One Thousand Nine Hundred Thirty Rupees Only"
    assert ctx["Opening_Balance"] == "1000.00"
    assert ctx["M_Total"] == "930.00"

    docx_bytes = render_bill_docx_from_template(TEMPLATE_PATH, ctx)
    # Original template untouched
    assert hashlib.sha256(TEMPLATE_PATH.read_bytes()).hexdigest() == orig_hash

    with zipfile.ZipFile(io.BytesIO(docx_bytes), "r") as z:
        doc_xml = z.read("word/document.xml").decode("utf-8")

    # No unpopulated guillemet placeholders remain
    assert "«" not in doc_xml
    assert "»" not in doc_xml
    assert "SYNTHETIC RESIDENT ONE" in doc_xml
    assert "2701901" in doc_xml
    assert "1930.00" in doc_xml
    assert "One Thousand Nine Hundred Thirty Rupees Only" in doc_xml
    # Balance due (1430.00) must NOT replace Grand Total (1930.00)
    assert "1430.00" not in doc_xml


def test_standalone_receipt_docx_contains_manual_allocation():
    bill, flat, resident = _synthetic_bill_flat_resident()
    payment = {
        "_id": ObjectId(),
        "effective_payment_date": datetime(2027, 1, 10, tzinfo=timezone.utc),
        "amount": Decimal("500.00"),
        "payment_mode": "UPI",
        "reference_number": "UTR-SYNTH-999",
        "remarks": "Synthetic partial payment",
    }
    receipt = {"receipt_number": "RCPT-2027-00001"}
    allocations = [
        {"bucket": "previous_outstanding_principal", "amount": Decimal("300.00")},
        {"bucket": "current_charges", "amount": Decimal("200.00")},
    ]

    docx_bytes = generate_standalone_receipt_docx(receipt, payment, allocations, bill, flat, resident)
    doc = Document(io.BytesIO(docx_bytes))
    full_text = "\n".join(p.text for p in doc.paragraphs)
    table_text = "\n".join(c.text for r in doc.tables[0].rows for c in r.cells)

    assert "RCPT-2027-00001" in full_text
    assert "10-01-2027" in full_text
    assert "SYNTHETIC RESIDENT ONE" in full_text
    assert "500.00" in full_text
    assert "UTR-SYNTH-999" in full_text
    assert "Previous Outstanding Principal" in table_text
    assert "300.00" in table_text
    assert "Current Maintenance Charges" in table_text
    assert "200.00" in table_text


def test_pdf_conversion_handles_missing_or_present_libreoffice(monkeypatch):
    monkeypatch.setattr(document_service.shutil, "which", lambda _: None)
    try:
        convert_docx_bytes_to_pdf(b"dummy")
        assert False, "Expected PdfConversionUnavailableError"
    except PdfConversionUnavailableError:
        pass


def test_unauthorized_document_downloads_rejected():
    client = TestClient(app, raise_server_exceptions=False)
    fake_id = str(ObjectId())
    r1 = client.get(f"/api/v1/billing/bills/{fake_id}/download?format=docx")
    r2 = client.get(f"/api/v1/payments/{fake_id}/receipt/download?format=docx")
    assert r1.status_code == 401
    assert r2.status_code == 401
