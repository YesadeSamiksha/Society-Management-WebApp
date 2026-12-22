from typing import Literal
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile

from app.core.security import get_current_admin
from app.db.client import get_db
from app.schemas.excel import (
    ExcelImportCommitRequest,
    ExcelImportCommitResponse,
    ExcelInspectResponse,
)
from app.services.excel_service import (
    commit_import_batch,
    export_workbook,
    inspect_and_stage_excel,
)

MAX_UPLOAD_BYTES = 10 * 1024 * 1024

router = APIRouter(prefix="/excel", tags=["excel"], dependencies=[Depends(get_current_admin)])


@router.post("/inspect", response_model=ExcelInspectResponse)
async def inspect_upload(file: UploadFile = File(...)):
    db = get_db()
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 10 MB limit.")
    try:
        return await inspect_and_stage_excel(db, file.filename or "upload.xlsx", data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/import/{batch_id}", response_model=ExcelImportCommitResponse)
async def import_staged_batch(
    batch_id: str,
    payload: ExcelImportCommitRequest = ExcelImportCommitRequest(),
    admin_user: str = Depends(get_current_admin),
):
    db = get_db()
    try:
        return await commit_import_batch(
            db,
            batch_id=batch_id,
            on_duplicate=payload.on_duplicate,
            actor=admin_user,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/export")
async def export_bills_excel(
    format: Literal["xlsm", "xlsx", "csv"] = Query(default="xlsm"),
):
    db = get_db()
    try:
        content, filename, export_warnings = await export_workbook(db, fmt=format)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc))

    media_types = {
        "xlsm": "application/vnd.ms-excel.sheet.macroEnabled.12",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "csv": "text/csv; charset=utf-8",
    }
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    if export_warnings:
        headers["X-Export-Warnings"] = " | ".join(export_warnings)

    return Response(content=content, media_type=media_types[format], headers=headers)
