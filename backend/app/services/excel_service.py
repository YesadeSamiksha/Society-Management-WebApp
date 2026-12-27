import asyncio
import csv
import hashlib
import io
import re
import warnings
import xml.etree.ElementTree as ET
import zipfile
from copy import copy
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from bson import ObjectId
from lxml import etree as lxml_etree
import openpyxl
from openpyxl.utils.exceptions import InvalidFileException
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase

from app.core.config import get_settings
from app.db.client import get_client
from app.db.decimal_utils import round_currency, to_decimal, to_decimal128
from app.db.tenant import tenant_query, tenant_storage_key
from app.db.tx_utils import OptimisticConcurrencyError, run_in_transaction
from app.services.audit_service import write_audit_log
from app.services.storage_service import StorageService
from app.utils.amount_in_words import amount_in_words

# Exact positional mapping A(1) .. AK(37) in Maintaince_Revise12.xlsm
COL_SR_NO = 1               # A
COL_BILL_MONTH = 2          # B
COL_BILL_NO = 3             # C
COL_FLAT_NO = 4             # D
COL_AREA = 5                # E
COL_NAME = 6                # F (PII)
COL_UNIT_AREA = 7           # G
COL_BILL_DATE = 8           # H
COL_OPENING_BALANCE = 9     # I
COL_MAINT_CHARGES = 10      # J
COL_SINKING_FUND = 11       # K
COL_GENERAL_FUND = 12       # L
COL_PARKING_CHARGES = 13    # M
COL_NON_OCCUPANCY = 14      # N
COL_LATE_PAYMENT = 15       # O
COL_REPAIR_FUND = 16        # P
COL_OTHER_CHARGES = 17      # Q
COL_M_TOTAL = 18            # R
COL_RECEIPT_NO = 19         # S
COL_PAYMENT_DATE = 20       # T
COL_PAYMENT_MODE = 21       # U
COL_CHEQUE_REF = 22         # V
COL_PAID_AMOUNT = 23        # W
COL_REMARKS = 24            # X
COL_LEGACY_Y = 25           # Y (Payment Duration)
COL_LEGACY_Z = 26           # Z (Delays Date)
COL_ANNUAL_INTEREST = 27    # AA
COL_LEGACY_AB = 28          # AB (Payable Interest)
COL_INTEREST_AMOUNT = 29    # AC
COL_LEGACY_AD = 30          # AD (Payment Date duplicate header)
COL_LEGACY_AE = 31          # AE (Payment Duration duplicate header)
COL_LEGACY_AF = 32          # AF (Annual Interst rate)
COL_LEGACY_AG = 33          # AG (0)
COL_GRAND_TOTAL = 34        # AH
COL_AMOUNT_WORDS = 35       # AI
COL_MOBILE_NO = 36          # AJ (PII)
COL_EMAIL_ID = 37           # AK (PII)

CHARGE_COLS = [
    (COL_MAINT_CHARGES, "maintenance_charges", "Maintenance Charges"),
    (COL_SINKING_FUND, "sinking_fund", "Sinking Fund"),
    (COL_GENERAL_FUND, "general_fund", "General Fund"),
    (COL_PARKING_CHARGES, "parking_charges", "Parking Charges"),
    (COL_NON_OCCUPANCY, "non_occupancy_charges", "Non Occupancy Charges"),
    (COL_LATE_PAYMENT, "late_payment_charges", "Late Payment Charges"),
    (COL_REPAIR_FUND, "repair_fund", "Repair Fund"),
    (COL_OTHER_CHARGES, "other_charges", "Other Charges"),
]

_EXCEL_HEADERS_A_TO_AK = [
    "Sr No", "Bill Month", "Bill No", "Flat No ", "Area", "Name", "Unit Area",
    "Bill date", "Opening Balance", "Maintaince Charges", "Sinking Fund",
    "General Fund", "Parking Charges", "Non Occupancy Charges", "Late Payment Charges",
    "Repair Fund", "Other Charges", "M Total", "Receipt No.", "Payment Date",
    "Cash /Cheque/NEFT/GPAY", "Cheque No Tran. ID.", "Paid Amount", "Remarks",
    "Payment Duration", "Delays Date", "Annual Interest", "Payable Interest",
    "Interest amount", "Payment Date", "Payment Duration", "Annual Interst rate",
    0, "Grand Total", "Amount in Words", "Mobile No", "Email ID",
]

_MONTH_PATTERNS = ("%B %y", "%b %y", "%b-%y", "%B-%y", "%B %Y", "%b %Y", "%Y-%m")


def normalize_flat_number(val: Any) -> str:
    if val is None:
        return ""
    return re.sub(r"\s+", " ", str(val).strip()).upper()


def _parse_decimal(
    val: Any,
    field_label: str,
    allow_blank: bool = True,
    allow_negative: bool = False,
) -> Tuple[Optional[Decimal], Optional[str]]:
    if val is None or (isinstance(val, str) and val.strip() == ""):
        return (Decimal("0.00"), None) if allow_blank else (None, f"{field_label} is required")
    if isinstance(val, bool):
        return None, f"{field_label} must be numeric"
    try:
        dec = Decimal(str(val).strip())
    except (InvalidOperation, ValueError):
        return None, f"{field_label} is not a valid number"
    if not allow_negative and dec < Decimal("0"):
        return None, f"{field_label} cannot be negative"
    return dec, None


def _parse_bill_month(val: Any) -> Tuple[Optional[int], Optional[int], Optional[str], Optional[str]]:
    if val is None or (isinstance(val, str) and not val.strip()):
        return None, None, None, "Bill Month is required"
    if isinstance(val, (datetime, date)):
        return val.year, val.month, val.strftime("%B %y"), None
    text = re.sub(r"\s+", " ", str(val).strip())
    for fmt in _MONTH_PATTERNS:
        try:
            dt = datetime.strptime(text, fmt)
            return dt.year, dt.month, dt.strftime("%B %y"), None
        except ValueError:
            continue
    return None, None, None, f"Invalid Bill Month format: '{text}'"


def _parse_date(val: Any, field_label: str, required: bool = False) -> Tuple[Optional[date], Optional[str]]:
    if val is None or (isinstance(val, str) and not val.strip()):
        return (None, f"{field_label} is required") if required else (None, None)
    if isinstance(val, datetime):
        return val.date(), None
    if isinstance(val, date):
        return val, None
    text = str(val).strip()
    for fmt in ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d-%b-%y", "%d-%b-%Y"):
        try:
            return datetime.strptime(text, fmt).date(), None
        except ValueError:
            continue
    return None, f"Invalid {field_label}: '{text}'"


def _to_utc_dt(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def _format_phone(val: Any) -> Optional[str]:
    """Store phone numbers as strings without inventing unrecoverable leading zeros."""
    if val is None:
        return None
    s = str(val).strip()
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s or None


def _parse_and_validate_row(row_idx: int, vals: List[Any]) -> Tuple[Dict[str, Any], List[str], List[str]]:
    errors: List[str] = []
    warnings_list: List[str] = []

    def cell(col_1idx: int) -> Any:
        idx = col_1idx - 1
        return vals[idx] if idx < len(vals) else None

    flat_no = normalize_flat_number(cell(COL_FLAT_NO))
    if not flat_no:
        errors.append("Flat No is required")

    p_year, p_month, month_label, bm_err = _parse_bill_month(cell(COL_BILL_MONTH))
    if bm_err:
        errors.append(bm_err)

    bill_no_raw = cell(COL_BILL_NO)
    bill_no = str(bill_no_raw).strip() if bill_no_raw is not None and str(bill_no_raw).strip() else ""
    if not bill_no:
        errors.append("Bill No is required")

    bill_dt, bd_err = _parse_date(cell(COL_BILL_DATE), "Bill date", required=True)
    if bd_err:
        errors.append(bd_err)

    unit_area, ua_err = _parse_decimal(cell(COL_UNIT_AREA), "Unit Area", allow_blank=True)
    if ua_err:
        errors.append(ua_err)

    opening_bal, ob_err = _parse_decimal(
        cell(COL_OPENING_BALANCE),
        "Opening Balance",
        allow_blank=True,
        allow_negative=True,
    )
    if ob_err:
        errors.append(ob_err)

    is_advance_credit = opening_bal is not None and opening_bal < Decimal("0.00")

    line_items = []
    charges_sum = Decimal("0.00")
    has_charge_error = False
    for col_idx, code, desc in CHARGE_COLS:
        amt, c_err = _parse_decimal(cell(col_idx), desc, allow_blank=True, allow_negative=False)
        if c_err:
            errors.append(c_err)
            has_charge_error = True
        elif amt is not None and amt > Decimal("0.00"):
            line_items.append({"code": code, "description": desc, "amount": amt})
            charges_sum += amt

    m_total, mt_err = _parse_decimal(
        cell(COL_M_TOTAL),
        "M Total",
        allow_blank=False,
        allow_negative=is_advance_credit,
    )
    if mt_err:
        errors.append(mt_err)

    annual_rate, ar_err = _parse_decimal(cell(COL_ANNUAL_INTEREST), "Annual Interest", allow_blank=True)
    if ar_err:
        errors.append(ar_err)
    elif cell(COL_ANNUAL_INTEREST) is not None and annual_rate != Decimal("0.12"):
        warnings_list.append(f"Annual Interest rate in sheet ({annual_rate}) differs from configured 0.12")

    interest_amt, ia_err = _parse_decimal(
        cell(COL_INTEREST_AMOUNT),
        "Interest amount",
        allow_blank=True,
        allow_negative=is_advance_credit,
    )
    if ia_err:
        errors.append(ia_err)

    grand_total, gt_err = _parse_decimal(
        cell(COL_GRAND_TOTAL),
        "Grand Total",
        allow_blank=False,
        allow_negative=is_advance_credit,
    )
    if gt_err:
        errors.append(gt_err)

    charges_r = round_currency(charges_sum)
    opening_raw_r = round_currency(opening_bal) if opening_bal is not None else None
    m_total_r = round_currency(m_total) if m_total is not None else None
    interest_raw_r = round_currency(interest_amt) if interest_amt is not None else None
    grand_r = round_currency(grand_total) if grand_total is not None else None

    accounting_convention = "standard"
    record_type = "STANDARD"
    opening_credit_balance = Decimal("0.00")
    normalized_opening_principal = (
        opening_raw_r if (opening_raw_r is not None and opening_raw_r > Decimal("0.00")) else Decimal("0.00")
    )
    negative_interest_flagged = False
    valid_interest_r = (
        interest_raw_r if (interest_raw_r is not None and interest_raw_r >= Decimal("0.00")) else Decimal("0.00")
    )

    if is_advance_credit and opening_raw_r is not None:
        record_type = "HISTORICAL_ADVANCE_CREDIT"
        opening_credit_balance = abs(opening_raw_r)
        warnings_list.append("Historical advance/credit opening balance detected (HISTORICAL_ADVANCE_CREDIT).")
        if interest_raw_r is not None and interest_raw_r < Decimal("0.00"):
            negative_interest_flagged = True
            warnings_list.append(
                "Negative historical interest value detected in source workbook; excluded from payable interest and flagged for administrator review."
            )

    if not has_charge_error and m_total_r is not None and opening_raw_r is not None:
        if is_advance_credit:
            expected_leg_m = round_currency(opening_raw_r + charges_r)
            if m_total_r == charges_r or m_total_r == expected_leg_m:
                if m_total_r == expected_leg_m:
                    accounting_convention = "legacy_advance_credit"
                    warnings_list.append(
                        "Legacy accounting convention detected: M Total includes Opening Balance."
                    )
                else:
                    accounting_convention = "standard_advance_credit"
                if interest_raw_r is not None and grand_r is not None:
                    expected_gt = round_currency(opening_raw_r + m_total_r + interest_raw_r)
                    if grand_r != expected_gt:
                        errors.append(
                            f"Grand Total ({grand_total}) does not equal Opening Balance + M Total + Interest ({expected_gt})"
                        )
            else:
                errors.append(f"M Total ({m_total}) does not match sum of charge heads ({charges_r})")
                if interest_raw_r is not None and grand_r is not None:
                    expected_gt = round_currency(opening_raw_r + m_total_r + interest_raw_r)
                    if grand_r != expected_gt:
                        errors.append(
                            f"Grand Total ({grand_total}) does not equal Opening Balance + M Total + Interest ({expected_gt})"
                        )
        elif m_total_r == charges_r:
            if interest_raw_r is not None and grand_r is not None:
                expected_gt = round_currency(opening_raw_r + m_total_r + interest_raw_r)
                if grand_r != expected_gt:
                    errors.append(
                        f"Grand Total ({grand_total}) does not equal Opening Balance + M Total + Interest ({expected_gt})"
                    )
        elif opening_raw_r > Decimal("0.00") and m_total_r == round_currency(opening_raw_r + charges_r):
            if interest_raw_r is not None and grand_r is not None:
                expected_legacy_gt = round_currency(opening_raw_r + m_total_r + interest_raw_r)
                if grand_r != expected_legacy_gt:
                    errors.append(
                        f"Grand Total ({grand_total}) does not equal Opening Balance + M Total + Interest ({expected_legacy_gt})"
                    )
                else:
                    accounting_convention = "legacy"
                    record_type = "LEGACY_OPENING_IN_MTOTAL"
                    warnings_list.append(
                        "Legacy accounting convention detected: M Total includes Opening Balance."
                    )
        else:
            errors.append(f"M Total ({m_total}) does not match sum of charge heads ({charges_r})")
            if interest_raw_r is not None and grand_r is not None:
                expected_gt = round_currency(opening_raw_r + m_total_r + interest_raw_r)
                if grand_r != expected_gt:
                    errors.append(
                        f"Grand Total ({grand_total}) does not equal Opening Balance + M Total + Interest ({expected_gt})"
                    )

    paid_amt, pa_err = _parse_decimal(cell(COL_PAID_AMOUNT), "Paid Amount", allow_blank=True)
    if pa_err:
        errors.append(pa_err)

    pay_dt, pd_err = _parse_date(cell(COL_PAYMENT_DATE), "Payment Date", required=False)
    if pd_err:
        errors.append(pd_err)

    receipt_raw = cell(COL_RECEIPT_NO)
    receipt_no = str(receipt_raw).strip() if receipt_raw is not None and str(receipt_raw).strip() else None
    if receipt_no and receipt_no.endswith(".0") and receipt_no[:-2].isdigit():
        receipt_no = receipt_no[:-2]

    parsed = {
        "row_number": row_idx,
        "sr_no": cell(COL_SR_NO),
        "flat_number": flat_no,
        "area_label": str(cell(COL_AREA)).strip() if cell(COL_AREA) is not None else None,
        "unit_area_sqft": unit_area or Decimal("0.00"),
        "resident_name": str(cell(COL_NAME)).strip() if cell(COL_NAME) is not None else "",
        "phone": _format_phone(cell(COL_MOBILE_NO)),
        "email": str(cell(COL_EMAIL_ID)).strip() if cell(COL_EMAIL_ID) is not None else None,
        "period_year": p_year,
        "period_month": p_month,
        "bill_month_label": month_label,
        "bill_number": bill_no,
        "bill_date": bill_dt,
        "opening_balance": normalized_opening_principal,
        "opening_credit_balance": opening_credit_balance,
        "line_items": line_items,
        "current_charges": charges_r,
        "m_total": m_total_r or Decimal("0.00"),
        "interest_amount": valid_interest_r,
        "normalized_total_payable": round_currency(
            normalized_opening_principal + charges_r + valid_interest_r
        ),
        "grand_total": grand_r or Decimal("0.00"),
        "accounting_convention": accounting_convention,
        "record_type": record_type,
        "negative_interest_review_required": negative_interest_flagged,
        "amount_in_words": str(cell(COL_AMOUNT_WORDS)).strip() if cell(COL_AMOUNT_WORDS) is not None else "",
        "paid_amount": paid_amt or Decimal("0.00"),
        "payment_date": pay_dt,
        "receipt_number": receipt_no,
        "payment_mode": str(cell(COL_PAYMENT_MODE)).strip().upper() if cell(COL_PAYMENT_MODE) is not None else None,
        "reference_number": str(cell(COL_CHEQUE_REF)).strip() if cell(COL_CHEQUE_REF) is not None else None,
        "remarks": str(cell(COL_REMARKS)).strip() if cell(COL_REMARKS) is not None else None,
        "legacy_fields": {
            "accounting_convention": accounting_convention,
            "record_type": record_type,
            "source_opening_balance": str(opening_raw_r or Decimal("0.00")),
            "source_m_total": str(m_total_r or Decimal("0.00")),
            "source_interest_amount": str(interest_raw_r or Decimal("0.00")),
            "source_grand_total": str(grand_r or Decimal("0.00")),
            "negative_interest_flagged": negative_interest_flagged,
            "Y_payment_duration": cell(COL_LEGACY_Y),
            "Z_delays_date": cell(COL_LEGACY_Z),
            "AB_payable_interest": cell(COL_LEGACY_AB),
            "AD_payment_date": cell(COL_LEGACY_AD),
            "AE_payment_duration": cell(COL_LEGACY_AE),
            "AF_annual_interest_rate": cell(COL_LEGACY_AF),
            "AG_col": cell(COL_LEGACY_AG),
        },
    }
    return parsed, errors, warnings_list


def _build_validation_entry(idx: int, p: Dict[str, Any], errs: List[str], warns: List[str]) -> Dict[str, Any]:
    return {
        "row_number": idx,
        "flat_number": p["flat_number"] or None,
        "bill_number": p["bill_number"] or None,
        "bill_month": p["bill_month_label"],
        "is_valid": len(errs) == 0,
        "record_type": p["record_type"],
        "opening_credit_balance": str(p["opening_credit_balance"]),
        "errors": errs,
        "warnings": warns,
    }


def _parse_spreadsheet_bytes(
    ext: str,
    data: bytes,
) -> Tuple[List[str], List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """Synchronously parse CSV/XLSX/XLSM bytes in a worker thread with safe error mapping."""
    unsupported_warnings: List[str] = []
    parsed_rows: List[Dict[str, Any]] = []
    validation_summary: List[Dict[str, Any]] = []
    sheets: List[str] = []

    try:
        if ext == ".csv":
            sheets = ["CSV"]
            text = data.decode("utf-8-sig")
            reader = list(csv.reader(io.StringIO(text)))
            data_rows = reader[1:] if len(reader) > 1 else []
            for idx, row_vals in enumerate(data_rows, start=2):
                if not any(str(v).strip() for v in row_vals if v is not None):
                    continue
                p, errs, warns = _parse_and_validate_row(idx, row_vals)
                parsed_rows.append({"parsed": p, "is_valid": len(errs) == 0, "errors": errs, "warnings": warns})
                validation_summary.append(_build_validation_entry(idx, p, errs, warns))
        else:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
                try:
                    sheets = wb.sheetnames
                    if not sheets:
                        raise ValueError("Workbook contains no sheets.")
                    ws = wb["Data"] if "Data" in sheets else wb[sheets[0]]
                    for idx, row_vals in enumerate(ws.iter_rows(min_row=2, max_col=37, values_only=True), start=2):
                        vals = list(row_vals)
                        if not any(v is not None and str(v).strip() != "" for v in vals):
                            continue
                        p, errs, warns = _parse_and_validate_row(idx, vals)
                        parsed_rows.append({"parsed": p, "is_valid": len(errs) == 0, "errors": errs, "warnings": warns})
                        validation_summary.append(_build_validation_entry(idx, p, errs, warns))
                finally:
                    wb.close()
            for w in caught:
                msg = str(w.message)
                if "Data Validation extension is not supported" in msg:
                    msg = (
                        "Excel data-validation extension detected. "
                        "It is ignored during read-only inspection and preserved during XLSM export."
                    )
                if msg not in unsupported_warnings:
                    unsupported_warnings.append(msg)
    except (
        zipfile.BadZipFile,
        InvalidFileException,
        ET.ParseError,
        lxml_etree.XMLSyntaxError,
        UnicodeDecodeError,
        csv.Error,
        KeyError,
        IndexError,
        OSError,
    ) as exc:
        raise ValueError(
            "Invalid or corrupted spreadsheet file. Please upload a valid .xlsx, .xlsm, or .csv file."
        ) from exc

    return sheets, parsed_rows, validation_summary, unsupported_warnings


async def inspect_and_stage_excel(
    db: AsyncDatabase,
    filename: str,
    data: bytes,
    society_id: Optional[ObjectId] = None,
) -> Dict[str, Any]:
    """
    Read-only inspection and validation of uploaded .xlsm / .xlsx / .csv.
    Does not write to flats, residents, bills, payments, or payment_allocations.
    Returns row-level validation without exposing resident PII.
    """
    ext = Path(filename).suffix.lower()
    if ext not in (".xlsm", ".xlsx", ".csv"):
        raise ValueError(f"Unsupported file extension: {ext}")

    file_hash = hashlib.sha256(data).hexdigest()
    existing_batch = await db.import_batches.find_one(
        tenant_query(society_id, {"file_hash": file_hash, "status": "committed"})
    )
    duplicate_file_warning = existing_batch is not None

    sheets, parsed_rows, validation_summary, unsupported_warnings = await asyncio.to_thread(
        _parse_spreadsheet_bytes, ext, data
    )

    storage = StorageService()
    storage_key, _ = await asyncio.to_thread(
        storage.put_bytes,
        tenant_storage_key(society_id, f"imports/{file_hash}_{Path(filename).name}"),
        data,
    )

    valid_count = sum(1 for r in validation_summary if r["is_valid"])
    error_count = len(validation_summary) - valid_count
    valid_parsed = [r["parsed"] for r in parsed_rows if r["is_valid"]]
    est_flats = len({p["flat_number"] for p in valid_parsed if p.get("flat_number")})
    est_residents = len({p["flat_number"] for p in valid_parsed if p.get("resident_name")})
    est_bills = len(valid_parsed)
    est_hist_payments = sum(1 for p in valid_parsed if p["paid_amount"] > Decimal("0.00"))
    est_advance_credits = sum(1 for p in valid_parsed if p.get("opening_credit_balance", Decimal("0.00")) > Decimal("0.00"))

    batch_doc = {
        "filename": Path(filename).name,
        "file_type": ext,
        "file_hash": file_hash,
        "storage_key": storage_key,
        "status": "previewed",
        "sheets": sheets,
        "total_rows": len(validation_summary),
        "valid_rows": valid_count,
        "error_rows": error_count,
        "unsupported_extensions_warnings": unsupported_warnings,
        "staged_rows": _serialize_staged_rows(parsed_rows),
        "created_at": datetime.now(timezone.utc),
        "committed_at": None,
    }
    if society_id is not None:
        batch_doc["society_id"] = society_id
    res = await db.import_batches.insert_one(batch_doc)

    await write_audit_log(
        db,
        action="excel.inspected",
        entity_type="import_batch",
        entity_id=res.inserted_id,
        metadata={"batch_id": res.inserted_id, "valid_rows": valid_count, "status": "previewed"},
        society_id=society_id,
    )

    return {
        "batch_id": str(res.inserted_id),
        "filename": batch_doc["filename"],
        "file_type": ext,
        "file_hash": file_hash,
        "sheets": sheets,
        "total_rows": len(validation_summary),
        "valid_rows": valid_count,
        "error_rows": error_count,
        "estimated_flats_count": est_flats,
        "estimated_residents_count": est_residents,
        "estimated_bills_count": est_bills,
        "estimated_historical_payments_count": est_hist_payments,
        "estimated_advance_credit_count": est_advance_credits,
        "duplicate_file_warning": duplicate_file_warning,
        "unsupported_extensions_warnings": unsupported_warnings,
        "rows": validation_summary,
    }


def _serialize_staged_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out = []
    for item in rows:
        p = dict(item["parsed"])
        p["unit_area_sqft"] = to_decimal128(p["unit_area_sqft"])
        p["opening_balance"] = to_decimal128(p["opening_balance"])
        p["opening_credit_balance"] = to_decimal128(p["opening_credit_balance"])
        p["current_charges"] = to_decimal128(p["current_charges"])
        p["m_total"] = to_decimal128(p["m_total"])
        p["interest_amount"] = to_decimal128(p["interest_amount"])
        p["normalized_total_payable"] = to_decimal128(p["normalized_total_payable"])
        p["grand_total"] = to_decimal128(p["grand_total"])
        p["paid_amount"] = to_decimal128(p["paid_amount"])
        p["bill_date"] = _to_utc_dt(p["bill_date"]) if p["bill_date"] else None
        p["payment_date"] = _to_utc_dt(p["payment_date"]) if p["payment_date"] else None
        p["line_items"] = [
            {
                "code": li["code"],
                "description": li["description"],
                "amount": to_decimal128(li["amount"]),
            }
            for li in p["line_items"]
        ]
        out.append({
            "parsed": p,
            "is_valid": item["is_valid"],
            "errors": item["errors"],
            "warnings": item["warnings"],
        })
    return out


async def commit_import_batch(
    db: AsyncDatabase,
    batch_id: str,
    on_duplicate: str = "skip",
    actor: str = "admin",
    society_id: Optional[ObjectId] = None,
) -> Dict[str, Any]:
    """
    Commit validated rows from a staged import batch inside a MongoDB transaction.
    - Never overwrites existing historical bills.
    - Imports historical payments without inventing allocations (UNALLOCATED_HISTORICAL).
    """
    if not ObjectId.is_valid(batch_id):
        raise ValueError("Invalid batch ID.")
    batch_oid = ObjectId(batch_id)
    client = get_client()

    async def _tx(session: AsyncClientSession) -> Dict[str, Any]:
        batch = await db.import_batches.find_one(
            tenant_query(society_id, {"_id": batch_oid}), session=session
        )
        if not batch:
            raise ValueError("Import batch not found.")
        eff_society_id = society_id if society_id is not None else batch.get("society_id")

        if batch.get("status") == "committed" and batch.get("commit_summary"):
            return batch["commit_summary"]

        now_utc = datetime.now(timezone.utc)
        flats_created = 0
        flats_matched = 0
        bills_created = 0
        bills_skipped = 0
        payments_unallocated = 0
        payments_flagged = 0
        error_rows_skipped = 0

        for entry in batch.get("staged_rows", []):
            if not entry.get("is_valid"):
                error_rows_skipped += 1
                continue

            p = entry["parsed"]
            flat_no = p["flat_number"]

            # 1. Match or create flat by normalized flat_number within society
            flat = await db.flats.find_one(
                tenant_query(eff_society_id, {"flat_number": flat_no}), session=session
            )
            if flat is None:
                flat_doc = {
                    "flat_number": flat_no,
                    "wing": flat_no.split("/")[0] if "/" in flat_no else None,
                    "area_label": p.get("area_label") or flat_no,
                    "unit_area_sqft": p["unit_area_sqft"],
                    "status": "occupied",
                    "created_at": now_utc,
                    "updated_at": now_utc,
                }
                if eff_society_id is not None:
                    flat_doc["society_id"] = eff_society_id
                f_res = await db.flats.insert_one(flat_doc, session=session)
                flat_oid = f_res.inserted_id
                flats_created += 1
            else:
                flat_oid = flat["_id"]
                flats_matched += 1

            # 2. Match or create active primary resident
            resident = await db.residents.find_one(
                tenant_query(eff_society_id, {"flat_id": flat_oid, "is_active": True, "is_primary": True}),
                session=session,
            )
            if resident is None and p.get("resident_name"):
                res_doc = {
                    "flat_id": flat_oid,
                    "full_name": p["resident_name"],
                    "phone": p.get("phone"),
                    "email": p.get("email"),
                    "resident_type": "owner",
                    "is_primary": True,
                    "is_active": True,
                    "created_at": now_utc,
                    "updated_at": now_utc,
                }
                if eff_society_id is not None:
                    res_doc["society_id"] = eff_society_id
                r_res = await db.residents.insert_one(res_doc, session=session)
                resident_oid = r_res.inserted_id
            else:
                resident_oid = resident["_id"] if resident else None

            # 3. Check duplicate bill by (flat_id, period_year, period_month) OR bill_number
            existing_bill = await db.bills.find_one(
                tenant_query(
                    eff_society_id,
                    {"flat_id": flat_oid, "period_year": p["period_year"], "period_month": p["period_month"]},
                ),
                session=session,
            )
            if existing_bill is None:
                existing_bill = await db.bills.find_one(
                    tenant_query(eff_society_id, {"bill_number": p["bill_number"]}), session=session
                )

            if existing_bill is not None:
                if on_duplicate == "error":
                    raise ValueError(
                        f"Duplicate bill for flat {flat_no} / bill {p['bill_number']}."
                    )
                bills_skipped += 1
                bill_oid = existing_bill["_id"]
            else:
                paid_amt = to_decimal(p["paid_amount"])
                normalized_current = p.get("current_charges")
                if normalized_current is None:
                    normalized_current = to_decimal128(
                        sum((to_decimal(li["amount"]) for li in p["line_items"]), Decimal("0.00"))
                    )
                if p.get("normalized_total_payable") is not None:
                    normalized_payable = to_decimal(p["normalized_total_payable"])
                else:
                    normalized_payable = round_currency(
                        to_decimal(p["opening_balance"])
                        + to_decimal(normalized_current)
                        + to_decimal(p["interest_amount"])
                    )
                has_unallocated_payment = paid_amt > Decimal("0.00")

                # Balance due is reconciled only when no unallocated historical payment exists
                balance_due = None if has_unallocated_payment else normalized_payable
                bill_status = "unreconciled_historical" if has_unallocated_payment else "undistributed"
                is_legacy_conv = p.get("accounting_convention") == "legacy"
                words_val = (
                    amount_in_words(normalized_payable)
                    if is_legacy_conv
                    else (p["amount_in_words"] or amount_in_words(normalized_payable))
                )

                b_res = await db.bills.insert_one(
                    {
                        "bill_number": p["bill_number"],
                        "flat_id": flat_oid,
                        "resident_id": resident_oid,
                        "period_year": p["period_year"],
                        "period_month": p["period_month"],
                        "bill_month_label": p["bill_month_label"],
                        "bill_date": p["bill_date"],
                        "line_items": p["line_items"],
                        "previous_outstanding_principal": p["opening_balance"],
                        "current_charges": normalized_current,
                        "imported_historical_interest": p["interest_amount"],
                        "accumulated_interest": p["interest_amount"],
                        "total_accrued_interest": to_decimal128("0.00"),
                        "total_payable": to_decimal128(normalized_payable),
                        "paid_principal": to_decimal128("0.00"),
                        "paid_interest": to_decimal128("0.00"),
                        "paid_current_charges": to_decimal128("0.00"),
                        "paid_amount": p["paid_amount"],
                        "unallocated_paid_amount": p["paid_amount"] if has_unallocated_payment else to_decimal128("0.00"),
                        "balance_due": to_decimal128(balance_due) if balance_due is not None else None,
                        "balance_reconciled": not has_unallocated_payment,
                        "distribution_status": "undistributed",
                        "distribution_date": None,
                        "due_date": None,
                        "interest_accrual_start_date": None,
                        "last_interest_accrued_through_date": None,
                        "status": bill_status,
                        "original_amount_in_words": words_val,
                        "amount_in_words": words_val,
                        "opening_credit_balance": p.get("opening_credit_balance", to_decimal128("0.00")),
                        "approved_credit_applied": to_decimal128("0.00"),
                        "remaining_advance_credit": p.get("opening_credit_balance", to_decimal128("0.00")),
                        "negative_interest_review_required": bool(p.get("negative_interest_review_required", False)),
                        "record_type": p.get("record_type", "STANDARD"),
                        "legacy_excel_fields": p.get("legacy_fields", {}),
                        "sr_no": p.get("sr_no"),
                        "import_batch_id": batch_oid,
                        "version": 1,
                        "generated_at": now_utc,
                        "updated_at": now_utc,
                        **({"society_id": eff_society_id} if eff_society_id is not None else {}),
                    },
                    session=session,
                )
                bill_oid = b_res.inserted_id
                bills_created += 1

            # 4. Historical payment import (NO fake allocations, NEVER reduces component balances)
            paid_amt = to_decimal(p["paid_amount"])
            if paid_amt > Decimal("0.00"):
                # Duplicate payment detection
                dup_pay = None
                if p.get("receipt_number"):
                    dup_pay = await db.payments.find_one(
                        {"bill_id": bill_oid, "receipt_number": p["receipt_number"]},
                        session=session,
                    )
                if dup_pay is None and p.get("payment_date") is not None:
                    dup_pay = await db.payments.find_one(
                        {
                            "flat_id": flat_oid,
                            "bill_id": bill_oid,
                            "effective_payment_date": p["payment_date"],
                            "amount": p["paid_amount"],
                        },
                        session=session,
                    )

                if dup_pay is not None:
                    if on_duplicate == "error":
                        raise ValueError(f"Possible duplicate payment on row {p['row_number']}.")
                    # Flag ambiguous duplicate for review instead of silently creating another
                    await db.payments.update_one(
                        {"_id": dup_pay["_id"]},
                        {"$set": {"possible_duplicate": True, "needs_admin_review": True}},
                        session=session,
                    )
                    payments_flagged += 1
                else:
                    eff_dt = p.get("payment_date") or p["bill_date"]
                    rcpt_no = p.get("receipt_number") or f"HIST-{p['bill_number']}"
                    pay_res = await db.payments.insert_one(
                        {
                            "entry_type": "historical_import",
                            "flat_id": flat_oid,
                            "bill_id": bill_oid,
                            "effective_payment_date": eff_dt,
                            "recorded_at": now_utc,
                            "recorded_by": actor,
                            "amount": p["paid_amount"],
                            "payment_mode": p.get("payment_mode") or "UNKNOWN",
                            "reference_number": p.get("reference_number"),
                            "remarks": p.get("remarks"),
                            "allocation_mode": "UNALLOCATED_HISTORICAL",
                            "allocation_status": "unallocated",
                            "needs_admin_review": True,
                            "possible_duplicate": False,
                            **({"society_id": eff_society_id} if eff_society_id is not None else {}),
                            "policy_version": 0,
                            "receipt_number": rcpt_no,
                            "import_batch_id": batch_oid,
                        },
                        session=session,
                    )
                    # Note: intentionally NO payment_allocations inserted
                    payments_unallocated += 1
                    payments_flagged += 1

                    # Create receipt record only if receipt_number is unique
                    if not await db.receipts.find_one({"receipt_number": rcpt_no}, session=session):
                        await db.receipts.insert_one(
                            {
                                "receipt_number": rcpt_no,
                                "payment_id": pay_res.inserted_id,
                                "flat_id": flat_oid,
                                "bill_id": bill_oid,
                                "issued_date": eff_dt,
                                "amount": p["paid_amount"],
                                "is_historical_unallocated": True,
                                "created_at": now_utc,
                            },
                            session=session,
                        )

        summary = {
            "batch_id": batch_id,
            "status": "committed",
            "flats_created": flats_created,
            "flats_matched": flats_matched,
            "bills_created": bills_created,
            "bills_skipped": bills_skipped,
            "payments_imported_unallocated": payments_unallocated,
            "payments_flagged_for_review": payments_flagged,
            "error_rows_skipped": error_rows_skipped,
        }
        upd = await db.import_batches.update_one(
            {"_id": batch_oid, "status": "previewed"},
            {"$set": {"status": "committed", "committed_at": now_utc, "commit_summary": summary}},
            session=session,
        )
        if upd.matched_count == 0:
            raise OptimisticConcurrencyError("Import batch was modified concurrently; retrying.")
        await write_audit_log(
            db,
            action="excel.imported",
            entity_type="import_batch",
            entity_id=batch_oid,
            metadata={"batch_id": batch_oid, "valid_rows": bills_created, "status": "committed"},
            actor=actor,
            session=session,
            society_id=eff_society_id,
        )
        return summary

    return await run_in_transaction(client, _tx)


async def export_workbook(
    db: AsyncDatabase,
    fmt: str = "xlsm",
    society_id: Optional[ObjectId] = None,
) -> Tuple[bytes, str, List[str]]:
    """
    Export database records in XLSM, XLSX, or CSV format from a copy of
    backend/templates/Maintaince_Revise12.xlsm without modifying the original template.
    Returns (file_bytes, filename, warnings_list).
    """
    settings = get_settings()
    template_path = settings.resolved_templates_dir / "Maintaince_Revise12.xlsm"
    if not template_path.exists():
        raise FileNotFoundError("Excel export template is missing.")

    bills = await db.bills.find(tenant_query(society_id)).sort([("period_year", 1), ("period_month", 1), ("bill_number", 1)]).to_list(length=5000)
    flats_by_id = {f["_id"]: f for f in await db.flats.find(tenant_query(society_id)).to_list(length=2000)}
    residents_by_flat = {}
    for r in await db.residents.find(tenant_query(society_id, {"is_active": True})).to_list(length=2000):
        if r["flat_id"] not in residents_by_flat or r.get("is_primary"):
            residents_by_flat[r["flat_id"]] = r

    payments_by_bill: Dict[ObjectId, dict] = {}
    for p in await db.payments.find(tenant_query(society_id, {"entry_type": {"$ne": "reversal"}})).to_list(length=5000):
        payments_by_bill[p["bill_id"]] = p

    rows_data: List[List[Any]] = []
    for idx, b in enumerate(bills, start=1):
        flat = flats_by_id.get(b["flat_id"], {})
        res = residents_by_flat.get(b["flat_id"], {})
        pay = payments_by_bill.get(b["_id"])
        line_map = {li["code"]: float(round_currency(to_decimal(li["amount"]))) for li in b.get("line_items", [])}
        legacy = b.get("legacy_excel_fields", {})
        interest_val = to_decimal(b.get("imported_historical_interest", b.get("accumulated_interest", "0.00")))
        if to_decimal(b.get("accumulated_interest", "0.00")) > interest_val:
            interest_val = to_decimal(b["accumulated_interest"])

        row = [
            b.get("sr_no") or idx,
            b.get("bill_month_label", ""),
            int(b["bill_number"]) if str(b["bill_number"]).isdigit() else b["bill_number"],
            flat.get("flat_number", ""),
            flat.get("area_label", ""),
            res.get("full_name", ""),
            float(to_decimal(flat.get("unit_area_sqft", "0.00"))),
            b["bill_date"].replace(tzinfo=None) if hasattr(b["bill_date"], "replace") else b["bill_date"],
            float(round_currency(to_decimal(b["previous_outstanding_principal"]))),
            str(round_currency(Decimal(str(line_map.get("maintenance_charges", "0.00"))))),
            line_map.get("sinking_fund", 0.0),
            line_map.get("general_fund", None),
            line_map.get("parking_charges", None),
            line_map.get("non_occupancy_charges", None),
            line_map.get("late_payment_charges", None),
            line_map.get("repair_fund", None),
            line_map.get("other_charges", None),
            float(round_currency(to_decimal(b["current_charges"]))),
            pay.get("receipt_number") if pay else None,
            pay["effective_payment_date"].replace(tzinfo=None) if pay and hasattr(pay["effective_payment_date"], "replace") else None,
            pay.get("payment_mode") if pay else None,
            pay.get("reference_number") if pay else None,
            float(round_currency(to_decimal(b.get("paid_amount", "0.00")))) if to_decimal(b.get("paid_amount", "0.00")) > Decimal("0") else None,
            pay.get("remarks") if pay else None,
            legacy.get("Y_payment_duration"),
            legacy.get("Z_delays_date"),
            0.12,
            legacy.get("AB_payable_interest"),
            float(round_currency(interest_val)),
            legacy.get("AD_payment_date"),
            legacy.get("AE_payment_duration"),
            legacy.get("AF_annual_interest_rate"),
            legacy.get("AG_col", 0),
            float(round_currency(to_decimal(b["total_payable"]))),
            b.get("original_amount_in_words") or b.get("amount_in_words", ""),
            res.get("phone"),
            res.get("email"),
        ]
        rows_data.append(row)

    if fmt == "csv":
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(_EXCEL_HEADERS_A_TO_AK)
        writer.writerows(rows_data)
        return (
            buf.getvalue().encode("utf-8-sig"),
            "society_billing_export.csv",
            ["CSV format cannot retain Excel formatting, formulas, or VBA macros."],
        )

    keep_vba = fmt == "xlsm"
    tpl_bytes = template_path.read_bytes()
    export_warnings: List[str] = []

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        wb = openpyxl.load_workbook(io.BytesIO(tpl_bytes), keep_vba=keep_vba)
        ws = wb["Data"]

        # Capture template row-2 styles/number formats before clearing data rows
        row2_styles = [
            (
                copy(ws.cell(2, c).font),
                copy(ws.cell(2, c).fill),
                copy(ws.cell(2, c).border),
                copy(ws.cell(2, c).alignment),
                ws.cell(2, c).number_format,
            )
            for c in range(1, 38)
        ]

        # Clear only A..AK in rows 2..max_row (never blindly touch AL:BN or autofilter)
        for r in range(2, ws.max_row + 1):
            for c in range(1, 38):
                ws.cell(r, c).value = None

        for idx, row_vals in enumerate(rows_data, start=2):
            for c, val in enumerate(row_vals, start=1):
                cell = ws.cell(idx, c)
                cell.value = val
                font, fill, border, align, num_fmt = row2_styles[c - 1]
                cell.font = copy(font)
                cell.fill = copy(fill)
                cell.border = copy(border)
                cell.alignment = copy(align)
                cell.number_format = num_fmt

        out_buf = io.BytesIO()
        wb.save(out_buf)
        wb.close()

    for w in caught:
        msg = str(w.message)
        if msg not in export_warnings:
            export_warnings.append(msg)

    out_bytes = out_buf.getvalue()

    # Restore any <definedNames> (such as _xlnm._FilterDatabase) and <extLst> (x14:dataValidations)
    # dropped by OpenPyXL on load
    from lxml import etree as _et
    _SS_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    with zipfile.ZipFile(io.BytesIO(tpl_bytes), "r") as z_src:
        src_wb_root = _et.fromstring(z_src.read("xl/workbook.xml"))
        src_dn = src_wb_root.find(f"{{{_SS_NS}}}definedNames")
        src_sheet1_ext = None
        if "xl/worksheets/sheet1.xml" in z_src.namelist():
            src_ws_root = _et.fromstring(z_src.read("xl/worksheets/sheet1.xml"))
            src_sheet1_ext = src_ws_root.find(f"{{{_SS_NS}}}extLst")

    restored_ext = False
    if (src_dn is not None and len(src_dn) > 0) or src_sheet1_ext is not None:
        patched_buf = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(out_bytes), "r") as zin, zipfile.ZipFile(patched_buf, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                d = zin.read(item.filename)
                if item.filename == "xl/workbook.xml" and src_dn is not None and len(src_dn) > 0:
                    out_wb_root = _et.fromstring(d)
                    out_dn = out_wb_root.find(f"{{{_SS_NS}}}definedNames")
                    if out_dn is None:
                        out_wb_root.append(src_dn)
                        d = _et.tostring(out_wb_root, xml_declaration=True, encoding="UTF-8", standalone="yes")
                    elif len(out_dn) == 0:
                        out_wb_root.replace(out_dn, src_dn)
                        d = _et.tostring(out_wb_root, xml_declaration=True, encoding="UTF-8", standalone="yes")
                elif item.filename == "xl/worksheets/sheet1.xml" and src_sheet1_ext is not None:
                    out_ws_root = _et.fromstring(d)
                    out_ext = out_ws_root.find(f"{{{_SS_NS}}}extLst")
                    if out_ext is None:
                        out_ws_root.append(src_sheet1_ext)
                        d = _et.tostring(out_ws_root, xml_declaration=True, encoding="UTF-8", standalone="yes")
                    restored_ext = True
                zout.writestr(item, d)
        out_bytes = patched_buf.getvalue()

    if restored_ext:
        export_warnings = [
            (
                "Data Validation extension (x14:dataValidations) was restored from the source template after OpenPyXL export."
                if "Data Validation extension is not supported" in w
                else w
            )
            for w in export_warnings
        ]

    if keep_vba:
        # Verify exported xl/vbaProject.bin matches original byte-for-byte
        with zipfile.ZipFile(io.BytesIO(tpl_bytes), "r") as z_src, zipfile.ZipFile(io.BytesIO(out_bytes), "r") as z_out:
            if "xl/vbaProject.bin" not in z_out.namelist():
                raise RuntimeError("Exported XLSM is missing xl/vbaProject.bin")
            if hashlib.sha256(z_src.read("xl/vbaProject.bin")).hexdigest() != hashlib.sha256(z_out.read("xl/vbaProject.bin")).hexdigest():
                raise RuntimeError("Exported xl/vbaProject.bin does not match source template")

        # Verify exported workbook reopens cleanly
        wb_check = openpyxl.load_workbook(io.BytesIO(out_bytes), keep_vba=True)
        wb_check.close()
        return out_bytes, "society_billing_export.xlsm", export_warnings

    return out_bytes, "society_billing_export.xlsx", export_warnings
