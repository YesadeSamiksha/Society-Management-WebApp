import hashlib
import zipfile
from decimal import Decimal
from pathlib import Path
import io
import pytest

from app.core.config import get_settings
from app.db.decimal_utils import to_decimal
from app.schemas.payment import HistoricalAllocationRequest, ManualAllocationInput
from app.services import excel_service, reconciliation_service
from app.services.excel_service import (
    commit_import_batch,
    export_workbook,
    inspect_and_stage_excel,
)
from tests.test_phase1_financial_integrity import _FakeClient, _FakeCollection
from tests.test_phase2b_excel import _FakeExcelDB, _build_synthetic_xlsx, _valid_row

TEMPLATE_XLSM = Path(__file__).resolve().parents[1] / "templates" / "Maintaince_Revise12.xlsm"


@pytest.fixture
def conv_env(monkeypatch, tmp_path):
    db = _FakeExcelDB()
    db.reconciliation_operations = _FakeCollection()
    client = _FakeClient()
    monkeypatch.setattr(excel_service, "get_client", lambda: client)
    monkeypatch.setattr(reconciliation_service, "get_client", lambda: client)
    monkeypatch.setenv("LOCAL_STORAGE_DIR", str(tmp_path / "storage"))
    get_settings.cache_clear()
    yield db
    get_settings.cache_clear()


async def test_standard_and_zero_opening_conventions(conv_env):
    db = conv_env
    # Row 2: Opening=0, Maint=750, Sink=130, Gen=0 -> M Total=880, Interest=0, Grand=880
    r_zero = _valid_row(
        flat_no="Z/101",
        bill_no=2701101,
        opening=0,
        maint=750,
        sinking=130,
        m_total=880,
        interest=0,
        grand=880,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    # Row 3: Standard with non-zero opening=1000, charges=880, M Total=880, Interest=50, Grand=1930
    r_std = _valid_row(
        flat_no="Z/102",
        bill_no=2701102,
        opening=1000,
        maint=750,
        sinking=130,
        m_total=880,
        interest=50,
        grand=1930,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )

    res = await inspect_and_stage_excel(db, "std.xlsx", _build_synthetic_xlsx([r_zero, r_std]))
    assert res["valid_rows"] == 2
    assert res["error_rows"] == 0
    for row in res["rows"]:
        assert "Legacy accounting convention" not in " ".join(row["warnings"])

    comm = await commit_import_batch(db, res["batch_id"])
    assert comm["bills_created"] == 2
    assert to_decimal(db.bills.docs[1]["current_charges"]) == Decimal("880.00")
    assert to_decimal(db.bills.docs[1]["total_payable"]) == Decimal("1930.00")
    assert to_decimal(db.bills.docs[1]["balance_due"]) == Decimal("1930.00")


async def test_legacy_convention_normalizes_components_and_avoids_double_counting(conv_env):
    db = conv_env
    # Legacy: Opening=143, charges=853 (750+103), M Total=996 (143+853), Interest=1.43, Grand=1140.43 (143+996+1.43)
    r_leg_unpaid = _valid_row(
        flat_no="Z/201",
        bill_no=2701201,
        opening=143,
        maint=750,
        sinking=103,
        m_total=996,
        interest=1.43,
        grand=1140.43,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    # Legacy with historical payment: Opening=500, charges=833 (750+83), M Total=1333, Interest=5, Grand=1838, Paid=200
    r_leg_paid = _valid_row(
        flat_no="Z/202",
        bill_no=2701202,
        opening=500,
        maint=750,
        sinking=83,
        m_total=1333,
        interest=5,
        grand=1838,
        paid=200,
        rcpt="HIST-202",
    )

    res = await inspect_and_stage_excel(db, "legacy.xlsx", _build_synthetic_xlsx([r_leg_unpaid, r_leg_paid]))
    assert res["valid_rows"] == 2
    assert res["error_rows"] == 0
    for row in res["rows"]:
        assert "Legacy accounting convention detected: M Total includes Opening Balance." in row["warnings"]

    comm = await commit_import_batch(db, res["batch_id"])
    assert comm["bills_created"] == 2
    assert comm["payments_imported_unallocated"] == 1

    # Unpaid legacy bill normalized: 143 + 853 + 1.43 = 997.43 (NOT 1140.43)
    b1 = db.bills.docs[0]
    assert to_decimal(b1["previous_outstanding_principal"]) == Decimal("143.00")
    assert to_decimal(b1["current_charges"]) == Decimal("853.00")
    assert to_decimal(b1["imported_historical_interest"]) == Decimal("1.43")
    assert to_decimal(b1["total_payable"]) == Decimal("997.43")
    assert to_decimal(b1["balance_due"]) == Decimal("997.43")
    assert b1["legacy_excel_fields"]["accounting_convention"] == "legacy"
    assert b1["legacy_excel_fields"]["source_m_total"] == "996.00"
    assert b1["legacy_excel_fields"]["source_grand_total"] == "1140.43"

    # Paid legacy bill stays unreconciled until manual allocation, then reconciles to 500 + 833 + 5 - 200 = 1138.00
    b2 = db.bills.docs[1]
    assert b2["balance_due"] is None
    assert b2["status"] == "unreconciled_historical"
    p2 = db.payments.docs[0]
    assert p2["allocation_mode"] == "UNALLOCATED_HISTORICAL"

    await reconciliation_service.allocate_historical_payment(
        db,
        str(p2["_id"]),
        HistoricalAllocationRequest(
            idempotency_key="leg-recon-202",
            reason="Verified register",
            manual_allocation=ManualAllocationInput(
                principal_amount=Decimal("200.00"),
                interest_amount=Decimal("0.00"),
                current_charges_amount=Decimal("0.00"),
            ),
        ),
    )
    assert b2["balance_reconciled"] is True
    assert to_decimal(b2["balance_due"]) == Decimal("1138.00")
    assert to_decimal(b2["total_payable"]) == Decimal("1338.00")


async def test_rejects_invalid_legacy_grand_total_invalid_m_total_and_invalid_charges(conv_env):
    db = conv_env
    # 1. Legacy M Total (996 = 143+853), but wrong Grand Total (999 instead of 1140.43)
    bad_leg_gt = _valid_row(
        flat_no="Z/301",
        bill_no=2701301,
        opening=143,
        maint=750,
        sinking=103,
        m_total=996,
        interest=1.43,
        grand=999,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    # 2. Invalid M Total (neither 853 nor 996)
    bad_m_total = _valid_row(
        flat_no="Z/302",
        bill_no=2701302,
        opening=143,
        maint=750,
        sinking=103,
        m_total=900,
        interest=0,
        grand=1043,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )
    # 3. Invalid charge-head value (negative)
    bad_charge = _valid_row(
        flat_no="Z/303",
        bill_no=2701303,
        opening=0,
        maint=-10,
        sinking=100,
        m_total=90,
        interest=0,
        grand=90,
        paid=0,
        rcpt=None,
        pay_dt=None,
    )

    res = await inspect_and_stage_excel(
        db, "invalid.xlsx", _build_synthetic_xlsx([bad_leg_gt, bad_m_total, bad_charge])
    )
    assert res["valid_rows"] == 0
    assert res["error_rows"] == 3
    assert "Grand Total" in " ".join(res["rows"][0]["errors"])
    assert "M Total" in " ".join(res["rows"][1]["errors"])
    assert "cannot be negative" in " ".join(res["rows"][2]["errors"])


async def test_xlsm_export_preserves_macros_defined_names_and_x14_extension(conv_env):
    db = conv_env
    orig_hash = hashlib.sha256(TEMPLATE_XLSM.read_bytes()).hexdigest()

    xlsm_bytes, filename, warns = await export_workbook(db, fmt="xlsm")
    assert filename == "society_billing_export.xlsm"
    assert hashlib.sha256(TEMPLATE_XLSM.read_bytes()).hexdigest() == orig_hash
    assert any("x14:dataValidations" in w and "restored" in w for w in warns)

    with zipfile.ZipFile(io.BytesIO(xlsm_bytes), "r") as zout:
        assert "xl/vbaProject.bin" in zout.namelist()
        wb_xml = zout.read("xl/workbook.xml").decode("utf-8")
        ws1_xml = zout.read("xl/worksheets/sheet1.xml").decode("utf-8")
        assert "_xlnm._FilterDatabase" in wb_xml
        assert "dataValidations" in ws1_xml
