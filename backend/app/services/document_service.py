import io
import logging
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any, Dict, List
from docx import Document
from lxml import etree

from app.core.config import get_settings
from app.db.decimal_utils import round_currency, to_decimal

logger = logging.getLogger(__name__)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_TAG = f"{{{W_NS}}}"
_MERGEFIELD_RE = re.compile(r'MERGEFIELD\s+"?([A-Za-z0-9_]+)"?')


class PdfConversionUnavailableError(RuntimeError):
    """Raised when LibreOffice headless binary is not available on the host."""


class PdfConversionError(RuntimeError):
    """Raised when LibreOffice headless conversion fails, times out, or produces no output."""


class DocumentTemplateNotFoundError(FileNotFoundError):
    """Raised when a required Word document template is missing."""


def _populate_mergefields_in_xml(xml_bytes: bytes, context: Dict[str, Any]) -> bytes:
    """
    Populate Word complex MERGEFIELD fields in word/document.xml (including textboxes)
    while preserving all original fonts, borders, tables, alignment, and layout.
    """
    root = etree.fromstring(xml_bytes)

    for p in root.iter(f"{W_TAG}p"):
        in_field = False
        in_display = False
        instr_parts: List[str] = []
        display_runs: List[etree._Element] = []
        prev_field_in_p: str | None = None

        for child in list(p):
            if child.tag != f"{W_TAG}r":
                continue

            fld_char = child.find(f"{W_TAG}fldChar")
            if fld_char is not None:
                fld_type = fld_char.get(f"{W_TAG}fldCharType")
                if fld_type == "begin":
                    in_field = True
                    in_display = False
                    instr_parts = []
                    display_runs = []
                elif fld_type == "separate" and in_field:
                    in_display = True
                elif fld_type == "end" and in_field:
                    instr_text = "".join(instr_parts).strip()
                    m = _MERGEFIELD_RE.search(instr_text)
                    if m:
                        field_name = m.group(1)
                        # Avoid duplicating adjacent identical General_Fund field in template
                        if field_name == "General_Fund" and prev_field_in_p == "General_Fund":
                            value = ""
                        else:
                            value = str(context.get(field_name, ""))
                        prev_field_in_p = field_name

                        if display_runs:
                            first_t = display_runs[0].find(f"{W_TAG}t")
                            if first_t is None:
                                first_t = etree.SubElement(display_runs[0], f"{W_TAG}t")
                            first_t.text = value
                            for extra_r in display_runs[1:]:
                                for t_el in extra_r.findall(f"{W_TAG}t"):
                                    t_el.text = ""
                    in_field = False
                    in_display = False
                    instr_parts = []
                    display_runs = []
                continue

            if in_field and not in_display:
                for instr_el in child.findall(f"{W_TAG}instrText"):
                    if instr_el.text:
                        instr_parts.append(instr_el.text)
            elif in_field and in_display:
                display_runs.append(child)

    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone="yes")


def build_bill_merge_context(
    bill: dict,
    flat: dict,
    resident: dict | None,
) -> Dict[str, str]:
    """Map bill, flat, and resident records to exact Invoice Bill Format_Final.docx MERGEFIELDs."""
    line_map = {
        item["code"]: str(round_currency(to_decimal(item["amount"])))
        for item in bill.get("line_items", [])
    }
    bill_date = bill["bill_date"]
    bill_date_str = bill_date.strftime("%d-%m-%Y") if hasattr(bill_date, "strftime") else str(bill_date)

    return {
        "Bill_Month": bill.get("bill_month_label", ""),
        "Bill_No": bill["bill_number"],
        "Name": resident["full_name"] if resident else "",
        "Bill_date": bill_date_str,
        "Area": flat.get("area_label") or flat["flat_number"],
        "Unit_Area": str(round_currency(to_decimal(flat.get("unit_area_sqft", "0.00")))),
        "Maintaince_Charges": line_map.get("maintenance_charges", "0.00"),
        "Sinking_Fund": line_map.get("sinking_fund", "0.00"),
        "General_Fund": line_map.get("general_fund", "0.00"),
        "Parking_Charges": line_map.get("parking_charges", "0.00"),
        "Non_Occupancy_Charges": line_map.get("non_occupancy_charges", "0.00"),
        "Late_Payment_Charges": line_map.get("late_payment_charges", "0.00"),
        "Repair_Fund": line_map.get("repair_fund", "0.00"),
        "Other_Charges": line_map.get("other_charges", "0.00"),
        "Sr_No": "",
        "Opening_Balance": str(round_currency(to_decimal(bill["previous_outstanding_principal"]))),
        "M_Total": str(round_currency(to_decimal(bill["current_charges"]))),
        "Interest_amount": str(round_currency(to_decimal(bill["accumulated_interest"]))),
        "Grand_Total": str(round_currency(to_decimal(bill["total_payable"]))),
        "Amount_in_Words": bill.get("amount_in_words", ""),
        "Paid_Amount": "",
        "Cash_ChequeNEFTGPAY": "",
        "Cheque_No_Tran_ID": "",
        "Remarks": "",
    }


def render_bill_docx_from_template(template_path: Path, context: Dict[str, Any]) -> bytes:
    """
    Populate the original Word template read-only without modifying the source file.
    Preserves all styles, tables, fonts, borders, alignment, and textboxes.
    """
    if not template_path.exists():
        raise DocumentTemplateNotFoundError("Bill document template is missing.")

    out_buf = io.BytesIO()
    with zipfile.ZipFile(template_path, "r") as zin, zipfile.ZipFile(out_buf, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == "word/document.xml":
                data = _populate_mergefields_in_xml(data, context)
            zout.writestr(item, data)
    return out_buf.getvalue()


def generate_standalone_receipt_docx(
    receipt: dict,
    payment: dict,
    allocations: List[dict],
    bill: dict,
    flat: dict,
    resident: dict | None,
) -> bytes:
    """
    Generate a structured DOCX payment receipt (used because no standalone receipt-only
    DOCX template exists in templates/). Includes receipt number, effective payment date,
    flat/resident, amount, mode/reference, and manual allocation breakdown.
    """
    doc = Document()
    doc.add_heading("SURESH COMPLEX A, B, C, D, E, WING C.H.S. LTD.", level=1)
    doc.add_paragraph("PAYMENT RECEIPT").bold = True

    pay_date = payment["effective_payment_date"]
    pay_date_str = pay_date.strftime("%d-%m-%Y") if hasattr(pay_date, "strftime") else str(pay_date)

    doc.add_paragraph(f"Receipt No: {receipt['receipt_number']}")
    doc.add_paragraph(f"Payment Date: {pay_date_str}")
    doc.add_paragraph(f"Bill No: {bill['bill_number']} ({bill.get('bill_month_label', '')})")
    doc.add_paragraph(f"Flat No / Area: {flat.get('area_label') or flat['flat_number']}")
    doc.add_paragraph(f"Received With Thanks From: {resident['full_name'] if resident else ''}")
    doc.add_paragraph(f"Amount Received: Rs. {round_currency(to_decimal(payment['amount']))}")
    doc.add_paragraph(
        f"Payment Mode: {payment['payment_mode']} | Reference: {payment.get('reference_number') or 'N/A'}"
    )
    if payment.get("remarks"):
        doc.add_paragraph(f"Remarks: {payment['remarks']}")

    doc.add_paragraph("Allocation Breakdown (Manual):")
    table = doc.add_table(rows=1, cols=2)
    hdr = table.rows[0].cells
    hdr[0].text = "Component"
    hdr[1].text = "Allocated Amount (Rs.)"
    labels = {
        "previous_outstanding_principal": "Previous Outstanding Principal",
        "accumulated_interest": "Accumulated Interest",
        "current_charges": "Current Maintenance Charges",
    }
    for alloc in allocations:
        row = table.add_row().cells
        row[0].text = labels.get(alloc["bucket"], alloc["bucket"])
        row[1].text = str(round_currency(to_decimal(alloc["amount"])))

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def convert_docx_bytes_to_pdf(docx_bytes: bytes) -> bytes:
    """Convert DOCX bytes to PDF via isolated LibreOffice headless subprocess."""
    settings = get_settings()
    if shutil.which(settings.LIBREOFFICE_BIN) is None and not Path(settings.LIBREOFFICE_BIN).exists():
        raise PdfConversionUnavailableError(
            "PDF conversion is unavailable because LibreOffice is not installed on this host."
        )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        in_docx = tmp_path / "document.docx"
        in_docx.write_bytes(docx_bytes)
        profile_dir = tmp_path / f"lo_{uuid.uuid4().hex}"

        try:
            subprocess.run(
                [
                    settings.LIBREOFFICE_BIN,
                    "--headless",
                    f"-env:UserInstallation=file://{profile_dir.as_posix()}",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(tmp_path),
                    str(in_docx),
                ],
                check=True,
                timeout=60,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            logger.warning("LibreOffice binary missing during PDF conversion.")
            raise PdfConversionUnavailableError(
                "PDF conversion is unavailable because LibreOffice is not installed on this host."
            ) from exc
        except subprocess.TimeoutExpired as exc:
            logger.warning("LibreOffice PDF conversion timed out.")
            raise PdfConversionError("PDF conversion timed out.") from exc
        except subprocess.CalledProcessError as exc:
            logger.warning("LibreOffice PDF conversion failed with exit code %s.", exc.returncode)
            raise PdfConversionError("PDF conversion failed.") from exc
        except OSError as exc:
            logger.warning("LibreOffice PDF conversion failed due to OS error.")
            raise PdfConversionError("PDF conversion failed due to a system error.") from exc

        out_pdf = tmp_path / "document.pdf"
        if not out_pdf.exists():
            logger.warning("LibreOffice PDF conversion completed without producing an output file.")
            raise PdfConversionError("PDF conversion produced no output.")
        pdf_bytes = out_pdf.read_bytes()
        if not pdf_bytes:
            logger.warning("LibreOffice PDF conversion produced an empty output file.")
            raise PdfConversionError("PDF conversion produced empty output.")
        return pdf_bytes
