import hashlib
import io
import subprocess
import tempfile
import uuid
from pathlib import Path
from typing import Any, Dict, List
import openpyxl
import pandas as pd

from app.core.config import get_settings


def inspect_excel_bytes(filename: str, data: bytes) -> Dict[str, Any]:
    """Read-only inspection of .xlsm / .xlsx / .csv without modifying original file."""
    file_hash = hashlib.sha256(data).hexdigest()
    ext = Path(filename).suffix.lower()

    if ext == ".csv":
        df = pd.read_csv(io.BytesIO(data))
        return {
            "filename": filename,
            "file_type": ext,
            "file_hash": file_hash,
            "sheets": ["CSV"],
            "columns": list(df.columns),
            "total_rows": len(df),
        }

    if ext in (".xlsx", ".xlsm"):
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        sheets = wb.sheetnames
        first_ws = wb[sheets[0]]
        headers = [cell.value for cell in next(first_ws.iter_rows(min_row=1, max_row=1))]
        row_count = sum(1 for _ in first_ws.iter_rows(min_row=2))
        wb.close()
        return {
            "filename": filename,
            "file_type": ext,
            "file_hash": file_hash,
            "sheets": sheets,
            "columns": headers,
            "total_rows": row_count,
        }

    raise ValueError(f"Unsupported file extension: {ext}")


def export_recalculated_xlsx(rows: List[Dict[str, Any]], headers: List[str]) -> bytes:
    """
    Create an .xlsx export, recalculate formulas via LibreOffice headless,
    and verify both formulas and cached calculated values with OpenPyXL.
    """
    settings = get_settings()
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Data"
    ws.append(headers)
    for r in rows:
        ws.append([r.get(h, "") for h in headers])

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        raw_xlsx = tmp_path / "export_raw.xlsx"
        wb.save(raw_xlsx)

        profile_dir = tmp_path / f"lo_{uuid.uuid4().hex}"
        out_dir = tmp_path / "recalc"
        out_dir.mkdir(exist_ok=True)

        subprocess.run(
            [
                settings.LIBREOFFICE_BIN,
                "--headless",
                f"-env:UserInstallation=file://{profile_dir.as_posix()}",
                "--convert-to",
                "xlsx",
                "--outdir",
                str(out_dir),
                str(raw_xlsx),
            ],
            check=True,
            timeout=60,
        )
        recalc_path = out_dir / "export_raw.xlsx"

        # Verify workbook opens cleanly in both formula and cached-value modes
        wb_f = openpyxl.load_workbook(recalc_path, data_only=False)
        wb_v = openpyxl.load_workbook(recalc_path, data_only=True)
        wb_f.close()
        wb_v.close()
        return recalc_path.read_bytes()
