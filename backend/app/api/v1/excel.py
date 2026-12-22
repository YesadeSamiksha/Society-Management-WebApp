from datetime import datetime, timezone
from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile

from app.core.security import get_current_admin
from app.db.client import get_db
from app.services.excel_service import export_recalculated_xlsx, inspect_excel_bytes
from app.services.storage_service import StorageService

router = APIRouter(prefix="/excel", tags=["excel"], dependencies=[Depends(get_current_admin)])


@router.post("/inspect")
async def inspect_upload(file: UploadFile = File(...)):
    db = get_db()
    data = await file.read()
    try:
        info = inspect_excel_bytes(file.filename or "upload.xlsx", data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    storage = StorageService()
    key, _ = storage.put_bytes(f"imports/{info['file_hash']}_{info['filename']}", data)
    batch = {
        "filename": info["filename"],
        "file_type": info["file_type"],
        "file_hash": info["file_hash"],
        "storage_key": key,
        "status": "previewed",
        "total_rows": info["total_rows"],
        "columns": info["columns"],
        "created_at": datetime.now(timezone.utc),
    }
    res = await db.import_batches.insert_one(batch)
    info["batch_id"] = str(res.inserted_id)
    return info


@router.get("/export")
async def export_bills_excel():
    db = get_db()
    bills = await db.bills.find().to_list(length=5000)
    headers = [
        "Bill No",
        "Bill Month",
        "Opening Balance",
        "Current Charges",
        "Interest Amount",
        "Total Payable",
        "Paid Amount",
        "Balance Due",
        "Status",
    ]
    rows = [
        {
            "Bill No": b["bill_number"],
            "Bill Month": b.get("bill_month_label", ""),
            "Opening Balance": str(b["previous_outstanding_principal"]),
            "Current Charges": str(b["current_charges"]),
            "Interest Amount": str(b["accumulated_interest"]),
            "Total Payable": str(b["total_payable"]),
            "Paid Amount": str(b.get("paid_amount", "0.00")),
            "Balance Due": str(b["balance_due"]),
            "Status": b["status"],
        }
        for b in bills
    ]
    xlsx_bytes = export_recalculated_xlsx(rows, headers)
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="society_billing_export.xlsx"'},
    )
