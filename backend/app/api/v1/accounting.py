from datetime import date
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query

from app.core.rbac import AuthContext
from app.core.security import require_permission
from app.db.client import get_db
from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingMappingBulkUpdateRequest,
    AccountingMappingResponse,
    AccountingPeriodCreateRequest,
    AccountingPeriodResponse,
    AccountingPeriodUpdateRequest,
    AccountResponse,
    AccountUpdateRequest,
    BankAccountCreateRequest,
    BankAccountResponse,
    BankAccountUpdateRequest,
    OpeningBalanceDraftRequest,
    OpeningBalanceDraftResponse,
    ReadinessDetailsResponse,
    SocietyAccountingConfigResponse,
    SocietyAccountingConfigUpdateRequest,
)
from app.schemas.journal import (
    JournalActionRequest,
    JournalDraftCreateRequest,
    JournalDraftUpdateRequest,
    JournalEntryResponse,
    JournalListResponse,
    OpeningBalanceApproveRequest,
)
from app.schemas.treasury import (
    IncomeExpenseCreateRequest,
    IncomeExpenseListResponse,
    IncomeExpenseResponse,
    TreasuryActionRequest,
    VendorInvoiceCreateRequest,
    VendorInvoiceListResponse,
    VendorInvoiceResponse,
)
from app.services.accounting_foundation_service import (
    compute_accounting_readiness,
    create_account,
    create_bank_account,
    create_opening_balance_draft,
    create_period,
    get_account,
    get_accounting_config,
    list_accounting_mappings,
    list_accounts,
    list_bank_accounts,
    list_opening_balance_drafts,
    list_periods,
    seed_system_control_accounts,
    update_account,
    update_accounting_config,
    update_accounting_mappings,
    update_bank_account,
    update_period,
)
from app.services.journal_posting_service import (
    approve_and_post_journal,
    approve_and_post_opening_balance,
    create_journal_draft,
    get_journal_entry,
    list_journal_entries,
    post_eligible_journal,
    reject_journal,
    reverse_journal_entry,
    submit_journal_for_approval,
    update_journal_draft,
)
from app.services.treasury_service import (
    approve_income_expense,
    approve_vendor_invoice,
    create_income_expense,
    create_vendor_invoice,
    get_vendor_invoice,
    list_income_expenses,
    list_vendor_invoices,
    post_income_expense,
    post_vendor_invoice,
    reject_income_expense,
    reject_vendor_invoice,
    reverse_income_expense,
    reverse_vendor_invoice,
)
from app.services.society_structure_service import DuplicateResourceError

router = APIRouter(prefix="/accounting", tags=["accounting-foundation"])


def _map_err(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionError):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, LookupError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, DuplicateResourceError):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=400, detail=str(exc))


# ---------------- CHART OF ACCOUNTS ----------------

@router.get("/coa", response_model=List[AccountResponse])
async def list_coa_endpoint(
    account_group: Optional[str] = Query(default=None),
    active_only: Optional[bool] = Query(default=None),
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await list_accounts(get_db(), auth.society_id, account_group=account_group, active_only=active_only)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/coa", response_model=AccountResponse, status_code=201)
async def create_coa_endpoint(
    req: AccountCreateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await create_account(get_db(), auth.society_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/coa/seed-controls", response_model=List[AccountResponse])
async def seed_controls_endpoint(
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await seed_system_control_accounts(get_db(), auth.society_id, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.get("/coa/{account_id}", response_model=AccountResponse)
async def get_coa_endpoint(
    account_id: str,
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await get_account(get_db(), auth.society_id, account_id)
    except Exception as exc:
        raise _map_err(exc)


@router.patch("/coa/{account_id}", response_model=AccountResponse)
async def update_coa_endpoint(
    account_id: str,
    req: AccountUpdateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await update_account(get_db(), auth.society_id, account_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


# ---------------- ACCOUNTING PERIODS ----------------

@router.get("/periods", response_model=List[AccountingPeriodResponse])
async def list_periods_endpoint(
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await list_periods(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/periods", response_model=AccountingPeriodResponse, status_code=201)
async def create_period_endpoint(
    req: AccountingPeriodCreateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await create_period(get_db(), auth.society_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.patch("/periods/{period_id}", response_model=AccountingPeriodResponse)
async def update_period_endpoint(
    period_id: str,
    req: AccountingPeriodUpdateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await update_period(get_db(), auth.society_id, period_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


# ---------------- ACCOUNTING CONFIGURATION & READINESS ----------------

@router.get("/config", response_model=SocietyAccountingConfigResponse)
async def get_config_endpoint(
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await get_accounting_config(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.put("/config", response_model=SocietyAccountingConfigResponse)
async def update_config_endpoint(
    req: SocietyAccountingConfigUpdateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await update_accounting_config(get_db(), auth.society_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.get("/readiness", response_model=ReadinessDetailsResponse)
async def get_readiness_endpoint(
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        if auth.society_id is None:
            raise PermissionError("Society context is required.")
        return await compute_accounting_readiness(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


# ---------------- ACCOUNTING MAPPINGS ----------------

@router.get("/mappings", response_model=List[AccountingMappingResponse])
async def list_mappings_endpoint(
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await list_accounting_mappings(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.put("/mappings", response_model=List[AccountingMappingResponse])
async def update_mappings_endpoint(
    req: AccountingMappingBulkUpdateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await update_accounting_mappings(get_db(), auth.society_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


# ---------------- BANK ACCOUNTS ----------------

@router.get("/bank-accounts", response_model=List[BankAccountResponse])
async def list_bank_accounts_endpoint(
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await list_bank_accounts(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/bank-accounts", response_model=BankAccountResponse, status_code=201)
async def create_bank_account_endpoint(
    req: BankAccountCreateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await create_bank_account(get_db(), auth.society_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.patch("/bank-accounts/{bank_account_id}", response_model=BankAccountResponse)
async def update_bank_account_endpoint(
    bank_account_id: str,
    req: BankAccountUpdateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await update_bank_account(get_db(), auth.society_id, bank_account_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


# ---------------- OPENING BALANCE DRAFTS ----------------

@router.get("/opening-balances/drafts", response_model=List[OpeningBalanceDraftResponse])
async def list_ob_drafts_endpoint(
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await list_opening_balance_drafts(get_db(), auth.society_id)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/opening-balances/drafts", response_model=OpeningBalanceDraftResponse, status_code=201)
async def create_ob_draft_endpoint(
    req: OpeningBalanceDraftRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await create_opening_balance_draft(get_db(), auth.society_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/opening-balances/drafts/{draft_id}/approve", response_model=OpeningBalanceDraftResponse)
async def approve_ob_draft_endpoint(
    draft_id: str,
    req: OpeningBalanceApproveRequest,
    auth: AuthContext = Depends(require_permission("accounting:approve")),
):
    try:
        return await approve_and_post_opening_balance(
            get_db(),
            auth.society_id,
            draft_id,
            idempotency_key=req.idempotency_key,
            notes=req.notes,
            actor=auth.username,
        )
    except Exception as exc:
        raise _map_err(exc)


# ---------------- JOURNALS ----------------

@router.get("/journals", response_model=JournalListResponse)
async def list_journals_endpoint(
    status: Optional[str] = Query(default=None),
    voucher_type: Optional[str] = Query(default=None),
    financial_year: Optional[str] = Query(default=None),
    from_date: Optional[date] = Query(default=None),
    to_date: Optional[date] = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await list_journal_entries(
            get_db(),
            auth.society_id,
            status=status,
            voucher_type=voucher_type,
            financial_year=financial_year,
            from_date=from_date,
            to_date=to_date,
            page=page,
            page_size=page_size,
        )
    except Exception as exc:
        raise _map_err(exc)


@router.post("/journals", response_model=JournalEntryResponse, status_code=201)
async def create_journal_draft_endpoint(
    req: JournalDraftCreateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await create_journal_draft(get_db(), auth.society_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.get("/journals/{journal_id}", response_model=JournalEntryResponse)
async def get_journal_endpoint(
    journal_id: str,
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await get_journal_entry(get_db(), auth.society_id, journal_id)
    except Exception as exc:
        raise _map_err(exc)


@router.patch("/journals/{journal_id}", response_model=JournalEntryResponse)
async def update_journal_draft_endpoint(
    journal_id: str,
    req: JournalDraftUpdateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await update_journal_draft(get_db(), auth.society_id, journal_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/journals/{journal_id}/submit", response_model=JournalEntryResponse)
async def submit_journal_endpoint(
    journal_id: str,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await submit_journal_for_approval(get_db(), auth.society_id, journal_id, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/journals/{journal_id}/approve", response_model=JournalEntryResponse)
async def approve_journal_endpoint(
    journal_id: str,
    auth: AuthContext = Depends(require_permission("accounting:approve")),
):
    try:
        return await approve_and_post_journal(get_db(), auth.society_id, journal_id, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/journals/{journal_id}/reject", response_model=JournalEntryResponse)
async def reject_journal_endpoint(
    journal_id: str,
    req: JournalActionRequest,
    auth: AuthContext = Depends(require_permission("accounting:approve")),
):
    try:
        return await reject_journal(get_db(), auth.society_id, journal_id, req.reason, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/journals/{journal_id}/post", response_model=JournalEntryResponse)
async def post_journal_endpoint(
    journal_id: str,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await post_eligible_journal(get_db(), auth.society_id, journal_id, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/journals/{journal_id}/reverse", response_model=JournalEntryResponse)
async def reverse_journal_endpoint(
    journal_id: str,
    req: JournalActionRequest,
    auth: AuthContext = Depends(require_permission("accounting:reverse")),
):
    try:
        if not req.idempotency_key or not req.reason:
            raise ValueError("idempotency_key and reason are required to reverse a posted journal.")
        return await reverse_journal_entry(
            get_db(),
            auth.society_id,
            journal_id,
            idempotency_key=req.idempotency_key,
            reason=req.reason,
            reversal_date=req.reversal_date,
            actor=auth.username,
        )
    except Exception as exc:
        raise _map_err(exc)


# ---------------- VENDOR INVOICES ----------------

@router.get("/vendor-invoices", response_model=VendorInvoiceListResponse)
async def list_vendor_invoices_endpoint(
    status: Optional[str] = Query(default=None),
    vendor_id: Optional[str] = Query(default=None),
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await list_vendor_invoices(get_db(), auth.society_id, status=status, vendor_id=vendor_id)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/vendor-invoices", response_model=VendorInvoiceResponse, status_code=201)
async def create_vendor_invoice_endpoint(
    req: VendorInvoiceCreateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await create_vendor_invoice(get_db(), auth.society_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.get("/vendor-invoices/{invoice_id}", response_model=VendorInvoiceResponse)
async def get_vendor_invoice_endpoint(
    invoice_id: str,
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await get_vendor_invoice(get_db(), auth.society_id, invoice_id)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/vendor-invoices/{invoice_id}/approve", response_model=VendorInvoiceResponse)
async def approve_vendor_invoice_endpoint(
    invoice_id: str,
    auth: AuthContext = Depends(require_permission("accounting:approve")),
):
    try:
        return await approve_vendor_invoice(get_db(), auth.society_id, invoice_id, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/vendor-invoices/{invoice_id}/post", response_model=VendorInvoiceResponse)
async def post_vendor_invoice_endpoint(
    invoice_id: str,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await post_vendor_invoice(get_db(), auth.society_id, invoice_id, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/vendor-invoices/{invoice_id}/reject", response_model=VendorInvoiceResponse)
async def reject_vendor_invoice_endpoint(
    invoice_id: str,
    req: TreasuryActionRequest,
    auth: AuthContext = Depends(require_permission("accounting:approve")),
):
    try:
        return await reject_vendor_invoice(get_db(), auth.society_id, invoice_id, req.reason, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/vendor-invoices/{invoice_id}/reverse", response_model=VendorInvoiceResponse)
async def reverse_vendor_invoice_endpoint(
    invoice_id: str,
    req: TreasuryActionRequest,
    auth: AuthContext = Depends(require_permission("accounting:reverse")),
):
    try:
        if not req.idempotency_key or not req.reason:
            raise ValueError("idempotency_key and reason are required to reverse a vendor invoice.")
        return await reverse_vendor_invoice(
            get_db(),
            auth.society_id,
            invoice_id,
            idempotency_key=req.idempotency_key,
            reason=req.reason,
            reversal_date=req.reversal_date,
            actor=auth.username,
        )
    except Exception as exc:
        raise _map_err(exc)


# ---------------- INCOME & EXPENSES ----------------

@router.get("/income-expenses", response_model=IncomeExpenseListResponse)
async def list_income_expenses_endpoint(
    entry_type: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    auth: AuthContext = Depends(require_permission("accounting:read")),
):
    try:
        return await list_income_expenses(get_db(), auth.society_id, entry_type=entry_type, status=status)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/income-expenses", response_model=IncomeExpenseResponse, status_code=201)
async def create_income_expense_endpoint(
    req: IncomeExpenseCreateRequest,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await create_income_expense(get_db(), auth.society_id, req, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/income-expenses/{entry_id}/approve", response_model=IncomeExpenseResponse)
async def approve_income_expense_endpoint(
    entry_id: str,
    auth: AuthContext = Depends(require_permission("accounting:approve")),
):
    try:
        return await approve_income_expense(get_db(), auth.society_id, entry_id, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/income-expenses/{entry_id}/post", response_model=IncomeExpenseResponse)
async def post_income_expense_endpoint(
    entry_id: str,
    auth: AuthContext = Depends(require_permission("accounting:write")),
):
    try:
        return await post_income_expense(get_db(), auth.society_id, entry_id, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/income-expenses/{entry_id}/reject", response_model=IncomeExpenseResponse)
async def reject_income_expense_endpoint(
    entry_id: str,
    req: TreasuryActionRequest,
    auth: AuthContext = Depends(require_permission("accounting:approve")),
):
    try:
        return await reject_income_expense(get_db(), auth.society_id, entry_id, req.reason, actor=auth.username)
    except Exception as exc:
        raise _map_err(exc)


@router.post("/income-expenses/{entry_id}/reverse", response_model=IncomeExpenseResponse)
async def reverse_income_expense_endpoint(
    entry_id: str,
    req: TreasuryActionRequest,
    auth: AuthContext = Depends(require_permission("accounting:reverse")),
):
    try:
        if not req.idempotency_key or not req.reason:
            raise ValueError("idempotency_key and reason are required to reverse an entry.")
        return await reverse_income_expense(
            get_db(),
            auth.society_id,
            entry_id,
            idempotency_key=req.idempotency_key,
            reason=req.reason,
            reversal_date=req.reversal_date,
            actor=auth.username,
        )
    except Exception as exc:
        raise _map_err(exc)
