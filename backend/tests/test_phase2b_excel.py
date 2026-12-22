import hashlib
import io
import zipfile
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from bson import ObjectId
import openpyxl
import pytest
from fastapi.testclient import TestClient

from app.db.decimal_utils import round_currency, to_decimal
from app.main import app
from app.services import excel_service
from app.services.excel_service import (
    commit_import_batch,
    export_workbook,
    inspect_and_stage_excel,
)
from tests.test_phase1_financial_integrity import _FakeClient, _FakeCollection, _FakeDB

TEMPLATE_PATH = Path(__file__).resolve().parents[1] / "templates" / "Maintaince_Revise12.xlsm"


class _FakeExcelDB(_FakeDB):
    def __init__(self):
        super().__init__()
        self.flats = _FakeCollection()
        self.residents = _FakeCollection()
        self.import_batches = _FakeCollection()
        self.bill_distributions = _FakeCollection()


@pytest.fixture
def excel_env(monkeypatch):
    from app.services import billing_service, payment_service
    db = _FakeExcelDB()
    client = _FakeClient()
    monkeypatch.setattr(excel_service, "get_client", lambda: client)
    monkeypatch.setattr(billing_service, "get_client", lambda: client)
    monkeypatch.setattr(payment_service, "get_client", lambda: client)
    return db


def _build_synthetic_xlsx(rows: list[list]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(excel_service._EXCEL_HEADERS_A_TO_AK)
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _valid_row(
    flat_no="  z/901  ",
    bill_month=" January 27",
    bill_no=2701901,
    maint="750.00",
    sinking=130,
    m_total=880,
    opening=1000,
    interest=0,
    grand=1880,
    paid=500,
    rcpt="HIST-101",
    pay_dt=date(2027, 1, 10),
):
    row = [None] * 37
    row[0] = 1
    row[1] = bill_month
    row[2] = bill_no
    row[3] = flat_no
    row[4] = "Shop No.: - Z/901"
    row[5] = "SYNTHETIC RESIDENT"
    row[6] = 260
    row[7] = datetime(2027, 1, 1)
    row[8] = opening
    row[9] = maint
    row[10] = sinking
    row[17] = m_total
    row[18] = rcpt
    row[19] = pay_dt
    row[20] = "NEFT"
    row[21] = "UTR-SYNTH-1"
    row[22] = paid
    row[23] = "Historical import"
    row[24] = "legacy_y"
    row[25] = "legacy_z"
    row[26] = 0.12
    row[27] = "legacy_ab"
    row[28] = interest
    row[29] = "legacy_ad"
    row[30] = "legacy_ae"
    row[31] = "legacy_af"
    row[32] = 0
    row[33] = grand
    row[34] = "One Thousand Eight Hundred Eighty Rupees Only"
    row[35] = 9000000001
    row[36] = "synthetic@example.invalid"
    return row


async def test_import_validation_rules_and_preview_safety(excel_env):
    db = excel_env
    rows = [
        _valid_row(),                                               # Row 2: valid
        _valid_row(bill_no=2701902, flat_no="Z/902", opening=-10),  # Row 3: negative
        _valid_row(bill_no=2701903, flat_no="Z/903", m_total=999),  # Row 4: wrong M Total
        _valid_row(bill_no=2701904, flat_no="Z/904", grand=9999),   # Row 5: wrong Grand Total
        _valid_row(bill_no=2701905, flat_no="Z/905", bill_month="BadMonth"),  # Row 6: invalid bill month
        _valid_row(bill_no=2701906, flat_no="Z/906", pay_dt="not-a-date"),    # Row 7: invalid date
    ]
    xlsx_bytes = _build_synthetic_xlsx(rows)
    res = await inspect_and_stage_excel(db, "synthetic.xlsx", xlsx_bytes)

    assert res["total_rows"] == 6
    assert res["valid_rows"] == 1
    assert res["error_rows"] == 5
    # Preview must NEVER expose resident PII or write financial records
    assert "SYNTHETIC RESIDENT" not in str(res)
    assert "synthetic@example.invalid" not in str(res)
    assert len(db.flats.docs) == 0
    assert len(db.residents.docs) == 0
    assert len(db.bills.docs) == 0
    assert len(db.payments.docs) == 0
    assert len(db.payment_allocations.docs) == 0

    # Commit valid row only; invalid rows must not corrupt valid imported data
    summary = await commit_import_batch(db, res["batch_id"], on_duplicate="skip")
    assert summary["flats_created"] == 1
    assert summary["bills_created"] == 1
    assert summary["error_rows_skipped"] == 5
    assert summary["payments_imported_unallocated"] == 1

    # Normalized flat number & string phone
    assert db.flats.docs[0]["flat_number"] == "Z/901"
    assert db.residents.docs[0]["phone"] == "9000000001"

    # Unallocated historical payment integrity
    pay = db.payments.docs[0]
    assert pay["allocation_mode"] == "UNALLOCATED_HISTORICAL"
    assert pay["allocation_status"] == "unallocated"
    assert pay["needs_admin_review"] is True
    assert len(db.payment_allocations.docs) == 0

    # Unreconciled bill does NOT falsely reduce principal/interest
    bill = db.bills.docs[0]
    assert to_decimal(bill["previous_outstanding_principal"]) == Decimal("1000.00")
    assert to_decimal(bill["total_payable"]) == Decimal("1880.00")
    assert bill["balance_reconciled"] is False
    assert bill["balance_due"] is None

    # Repeated commit on same batch_id is idempotent
    summary2 = await commit_import_batch(db, res["batch_id"], on_duplicate="skip")
    assert summary2 == summary
    assert len(db.bills.docs) == 1
    assert len(db.payments.docs) == 1


async def test_duplicate_flat_bill_and_payment_handling(excel_env):
    db = excel_env
    # Two rows for same flat & month in a new workbook
    r1 = _valid_row(flat_no="Z/101", bill_no=2701101, rcpt="HIST-1")
    r2 = _valid_row(flat_no="Z/101", bill_no=2701101, rcpt="HIST-1")
    res = await inspect_and_stage_excel(db, "dups.xlsx", _build_synthetic_xlsx([r1, r2]))
    summary = await commit_import_batch(db, res["batch_id"], on_duplicate="skip")
    assert summary["flats_created"] == 1
    assert summary["bills_created"] == 1
    assert summary["bills_skipped"] == 1
    assert db.payments.docs[0]["possible_duplicate"] is True


async def test_vba_preservation_and_xlsm_xlsx_csv_exports(excel_env):
    db = excel_env
    orig_hash = hashlib.sha256(TEMPLATE_PATH.read_bytes()).hexdigest()

    # Import one synthetic record
    res = await inspect_and_stage_excel(db, "exp.xlsx", _build_synthetic_xlsx([_valid_row()]))
    await commit_import_batch(db, res["batch_id"])

    # Export XLSM
    xlsm_bytes, filename, warns = await export_workbook(db, fmt="xlsm")
    assert filename == "society_billing_export.xlsm"
    # Template untouched
    assert hashlib.sha256(TEMPLATE_PATH.read_bytes()).hexdigest() == orig_hash
    # OpenPyXL Data Validation warning is captured and reported
    assert any("Data Validation" in w for w in warns)

    # Verify xl/vbaProject.bin and _xlnm._FilterDatabase (Data!$A$1:$BN$97) are preserved
    with zipfile.ZipFile(TEMPLATE_PATH, "r") as z_src, zipfile.ZipFile(io.BytesIO(xlsm_bytes), "r") as z_out:
        assert "xl/vbaProject.bin" in z_out.namelist()
        assert z_src.read("xl/vbaProject.bin") == z_out.read("xl/vbaProject.bin")
        wb_xml = z_out.read("xl/workbook.xml").decode("utf-8")
        assert "_xlnm._FilterDatabase" in wb_xml
        assert "Data!$A$1:$BN$97" in wb_xml

    # Reopen exported XLSM and check headers, duplicate headers, legacy cols
    wb_out = openpyxl.load_workbook(io.BytesIO(xlsm_bytes), keep_vba=True)
    ws = wb_out["Data"]
    headers = [ws.cell(1, c).value for c in range(1, 38)]
    assert headers == excel_service._EXCEL_HEADERS_A_TO_AK
    assert ws.cell(2, 4).value == "Z/901"
    assert ws.cell(2, 25).value == "legacy_y"
    wb_out.close()

    # Export CSV includes explicit warning
    csv_bytes, csv_name, csv_warns = await export_workbook(db, fmt="csv")
    assert csv_name == "society_billing_export.csv"
    assert any("cannot retain" in w for w in csv_warns)
    assert b"Z/901" in csv_bytes


def test_excel_endpoints_require_admin_auth():
    client = TestClient(app, raise_server_exceptions=False)
    assert client.post("/api/v1/excel/inspect").status_code == 401
    assert client.post(f"/api/v1/excel/import/{ObjectId()}").status_code == 401
    assert client.get("/api/v1/excel/export?format=xlsm").status_code == 401


async def test_historical_interest_preserved_separately_and_included_once(excel_env):
    from app.schemas.billing import BillDistributionRequest
    from app.services import billing_service

    db = excel_env
    client = _FakeClient()
    row = _valid_row(
        flat_no="Z/701",
        bill_no=2701701,
        opening=1000,
        m_total=880,
        interest=50,
        grand=1930,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    res = await inspect_and_stage_excel(db, "hist_int.xlsx", _build_synthetic_xlsx([row]))
    await commit_import_batch(db, res["batch_id"])

    bill = db.bills.docs[0]
    assert to_decimal(bill["imported_historical_interest"]) == Decimal("50.00")
    assert to_decimal(bill["total_payable"]) == Decimal("1930.00")

    # Distribute & accrue 10 days of new interest on 1000 principal (3.33)
    from app.services.billing_service import accrue_interest_as_of, record_bill_distributions
    import app.services.billing_service as bs_mod
    bs_mod.get_client = lambda: client
    await record_bill_distributions(
        db,
        BillDistributionRequest(bill_ids=[str(bill["_id"])], distribution_date=date(2026, 7, 15)),
    )
    await accrue_interest_as_of(db, date(2026, 8, 24))

    updated = db.bills.docs[0]
    assert to_decimal(updated["imported_historical_interest"]) == Decimal("50.00")
    assert round_currency(to_decimal(updated["accumulated_interest"])) == Decimal("53.33")

    # Verify export does not duplicate imported interest
    xlsm_bytes, _, _ = await export_workbook(db, fmt="xlsm")
    wb_out = openpyxl.load_workbook(io.BytesIO(xlsm_bytes), keep_vba=True)
    assert wb_out["Data"].cell(2, 29).value == 53.33
    wb_out.close()


async def test_unreconciled_balance_never_treated_as_zero_or_accrued(excel_env, monkeypatch):
    from app.api.v1.billing import _serialize_bill
    from app.api.v1.summaries import get_billing_summary
    from app.schemas.payment import ManualAllocationInput, PaymentCreateRequest
    from app.services import billing_service, payment_service

    db = excel_env
    res = await inspect_and_stage_excel(db, "unrec.xlsx", _build_synthetic_xlsx([_valid_row(paid=500)]))
    await commit_import_batch(db, res["batch_id"])

    bill = db.bills.docs[0]
    serialized = _serialize_bill(bill)
    assert serialized["balance_due"] is None
    assert serialized["balance_reconciled"] is False

    # Payment service rejects new payment on unreconciled bill
    with pytest.raises(ValueError, match="unreconciled"):
        await payment_service.record_payment(
            db,
            PaymentCreateRequest(
                idempotency_key="unrec-pay-block-1",
                flat_id=str(bill["flat_id"]),
                bill_id=str(bill["_id"]),
                effective_payment_date=date(2027, 1, 15),
                amount=Decimal("100.00"),
                payment_mode="CASH",
                manual_allocation=ManualAllocationInput(principal_amount=Decimal("100.00")),
            ),
        )

    # Interest accrual skips unreconciled bill
    acc_res = await billing_service.accrue_interest_as_of(db, date(2027, 3, 1))
    assert acc_res["posted_bills"] == 0

    # Summary reports unreconciled separately, not as 0.00 settled
    monkeypatch.setattr("app.api.v1.summaries.get_db", lambda: db)
    summary = await get_billing_summary()
    assert summary["unreconciled_bills"] == 1
    assert summary["unreconciled_original_total"] == "1880.00"
    assert summary["total_amount_due"] == "0.00"


async def test_modified_workbook_copy_and_concurrent_commit_safety(excel_env):
    import asyncio
    db = excel_env

    row1 = _valid_row(flat_no="Z/801", bill_no=2701801, rcpt="HIST-801")
    b1 = await inspect_and_stage_excel(db, "copy1.xlsx", _build_synthetic_xlsx([row1]))

    # Concurrent commit on the same batch_id
    s1, s2 = await asyncio.gather(
        commit_import_batch(db, b1["batch_id"]),
        commit_import_batch(db, b1["batch_id"]),
    )
    assert len(db.flats.docs) == 1
    assert len(db.bills.docs) == 1
    assert len(db.payments.docs) == 1

    # Modified copy (different file_hash, same flat/bill/payment)
    row_mod = _valid_row(flat_no="Z/801", bill_no=2701801, rcpt="HIST-801")
    row_mod[23] = "Modified remarks"
    b2 = await inspect_and_stage_excel(db, "copy2_modified.xlsx", _build_synthetic_xlsx([row_mod]))
    assert b2["file_hash"] != b1["file_hash"]
    s_mod = await commit_import_batch(db, b2["batch_id"], on_duplicate="skip")
    assert s_mod["flats_created"] == 0
    assert s_mod["bills_created"] == 0
    assert s_mod["bills_skipped"] == 1
    assert len(db.flats.docs) == 1
    assert len(db.bills.docs) == 1
    assert len(db.payments.docs) == 1
    assert db.payments.docs[0]["possible_duplicate"] is True
