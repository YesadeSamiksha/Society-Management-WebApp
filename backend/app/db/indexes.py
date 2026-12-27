import inspect
from pymongo import ASCENDING, IndexModel
from pymongo.asynchronous.database import AsyncDatabase


async def _create_indexes(collection, models) -> None:
    res = collection.create_indexes(models)
    if inspect.isawaitable(res):
        await res


async def ensure_indexes(db: AsyncDatabase) -> None:
    """Create all required unique and query indexes idempotently."""
    await db.societies.create_indexes([
        IndexModel([("code", ASCENDING)], unique=True, name="uniq_society_code"),
    ])
    await db.wings.create_indexes([
        IndexModel([("society_id", ASCENDING), ("code", ASCENDING)], unique=True, name="uniq_wing_society_code"),
        IndexModel([("society_id", ASCENDING), ("name", ASCENDING)], unique=True, name="uniq_wing_society_name"),
    ])
    await db.committee_members.create_indexes([
        IndexModel([("society_id", ASCENDING), ("is_active", ASCENDING), ("designation", ASCENDING)], name="idx_committee_society_active"),
    ])
    await db.staff.create_indexes([
        IndexModel([("society_id", ASCENDING), ("emp_code", ASCENDING)], unique=True, name="uniq_staff_society_emp_code"),
    ])
    await db.vendors.create_indexes([
        IndexModel([("society_id", ASCENDING), ("name", ASCENDING)], unique=True, name="uniq_vendor_society_name"),
        IndexModel([("society_id", ASCENDING), ("service_category", ASCENDING), ("status", ASCENDING)], name="idx_vendor_society_cat"),
    ])
    await db.roles.create_indexes([
        IndexModel([("society_id", ASCENDING), ("name", ASCENDING)], unique=True, name="uniq_role_society_name"),
    ])
    await db.users.create_indexes([
        IndexModel([("society_id", ASCENDING), ("username", ASCENDING)], unique=True, name="uniq_user_society_username"),
        IndexModel([("username", ASCENDING)], name="idx_user_username"),
    ])
    await db.admin_users.create_indexes([
        IndexModel([("username", ASCENDING)], unique=True),
    ])
    await db.billing_settings.create_indexes([
        IndexModel([("code", ASCENDING)], unique=True),
    ])
    await db.maintenance_configs.create_indexes([
        IndexModel([("society_id", ASCENDING), ("code", ASCENDING)], unique=True, name="uniq_maint_cfg_society_code"),
        IndexModel([("society_id", ASCENDING), ("is_active", ASCENDING), ("effective_from", ASCENDING)], name="idx_maint_cfg_society_active"),
    ])
    await db.flats.create_indexes([
        IndexModel([("flat_number", ASCENDING)], unique=True),
        IndexModel([("society_id", ASCENDING), ("flat_number", ASCENDING)], name="idx_society_flat_number"),
    ])
    await db.residents.create_indexes([
        IndexModel([("flat_id", ASCENDING), ("is_active", ASCENDING)]),
        IndexModel([("society_id", ASCENDING), ("flat_id", ASCENDING), ("is_active", ASCENDING)], name="idx_society_resident_flat"),
    ])
    await db.bills.create_indexes([
        IndexModel([("flat_id", ASCENDING), ("period_year", ASCENDING), ("period_month", ASCENDING)], unique=True),
        IndexModel([("distribution_status", ASCENDING), ("due_date", ASCENDING)]),
        IndexModel([("flat_id", ASCENDING), ("status", ASCENDING)]),
        IndexModel(
            [("society_id", ASCENDING), ("bill_number", ASCENDING)],
            unique=True,
            partialFilterExpression={"society_id": {"$type": "objectId"}},
            name="uniq_society_bill_number",
        ),
        IndexModel([("society_id", ASCENDING), ("status", ASCENDING), ("due_date", ASCENDING)], name="idx_society_bill_status_due"),
    ])
    await db.bill_distributions.create_indexes([
        IndexModel([("bill_id", ASCENDING)], unique=True),
        IndexModel([("flat_id", ASCENDING), ("distribution_date", ASCENDING)]),
    ])
    await db.interest_ledger.create_indexes([
        IndexModel(
            [("bill_id", ASCENDING), ("period_start_date", ASCENDING), ("period_end_date", ASCENDING)],
            unique=True,
            partialFilterExpression={"entry_type": "accrual"},
            name="uniq_bill_accrual_period",
        ),
        IndexModel(
            [
                ("bill_id", ASCENDING),
                ("entry_type", ASCENDING),
                ("trigger_reference_id", ASCENDING),
                ("period_start_date", ASCENDING),
                ("period_end_date", ASCENDING),
            ],
            unique=True,
            partialFilterExpression={"trigger_reference_id": {"$exists": True}},
            name="uniq_bill_reconciliation_ref",
        ),
        IndexModel([("flat_id", ASCENDING), ("period_start_date", ASCENDING)]),
    ])
    await db.payments.create_indexes([
        IndexModel([("flat_id", ASCENDING), ("effective_payment_date", ASCENDING)]),
        IndexModel([("society_id", ASCENDING), ("flat_id", ASCENDING), ("effective_payment_date", ASCENDING)], name="idx_society_payment_flat_date"),
        IndexModel(
            [("idempotency_key", ASCENDING)],
            unique=True,
            partialFilterExpression={"idempotency_key": {"$type": "string"}},
            name="uniq_payment_idempotency_key",
        ),
    ])
    await db.payment_allocations.create_indexes([
        IndexModel([("payment_id", ASCENDING)]),
        IndexModel([("bill_id", ASCENDING)]),
        IndexModel(
            [("payment_id", ASCENDING), ("bucket", ASCENDING)],
            unique=True,
            partialFilterExpression={"entry_type": {"$in": ["allocation", "historical_reconciliation"]}},
            name="uniq_alloc_payment_bucket",
        ),
    ])
    await db.reconciliation_operations.create_indexes([
        IndexModel(
            [("idempotency_key", ASCENDING)],
            unique=True,
            name="uniq_recon_idempotency_key",
        ),
        IndexModel(
            [("society_id", ASCENDING), ("idempotency_key", ASCENDING)],
            name="idx_recon_society_idempotency",
        ),
        IndexModel(
            [("payment_id", ASCENDING), ("operation_type", ASCENDING)],
            name="idx_recon_payment_op",
        ),
    ])
    await db.receipts.create_indexes([
        IndexModel([("receipt_number", ASCENDING)], unique=True),
        IndexModel([("payment_id", ASCENDING)], unique=True),
    ])
    await db.import_batches.create_indexes([
        IndexModel([("file_hash", ASCENDING)]),
    ])
    await db.audit_logs.create_indexes([
        IndexModel([("created_at", ASCENDING), ("action", ASCENDING)]),
        IndexModel([("society_id", ASCENDING), ("created_at", ASCENDING)], name="idx_audit_society_created"),
    ])
    await db.member_ledger_entries.create_indexes([
        IndexModel(
            [("society_id", ASCENDING), ("source_type", ASCENDING), ("source_id", ASCENDING), ("entry_type", ASCENDING)],
            unique=True,
            name="uniq_ledger_society_source_entry",
        ),
        IndexModel(
            [("society_id", ASCENDING), ("flat_id", ASCENDING), ("transaction_date", ASCENDING), ("created_at", ASCENDING)],
            name="idx_ledger_society_flat_date",
        ),
        IndexModel(
            [("society_id", ASCENDING), ("entry_type", ASCENDING), ("transaction_date", ASCENDING)],
            name="idx_ledger_society_type_date",
        ),
    ])
    await db.login_rate_limits.create_indexes([
        IndexModel([("key", ASCENDING)], unique=True, name="uniq_login_rate_limit_key"),
        IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_login_rate_limit_expires"),
    ])
    await db.revoked_tokens.create_indexes([
        IndexModel([("jti", ASCENDING)], unique=True, name="uniq_revoked_jti"),
        IndexModel([("expires_at", ASCENDING)], expireAfterSeconds=0, name="ttl_revoked_expires"),
    ])
    await db.credit_transactions.create_indexes([
        IndexModel([("bill_id", ASCENDING), ("created_at", ASCENDING)]),
        IndexModel([("flat_id", ASCENDING), ("created_at", ASCENDING)]),
        IndexModel([("idempotency_key", ASCENDING)], unique=True, name="uniq_credit_tx_idempotency_key"),
        IndexModel(
            [("reverses_transaction_id", ASCENDING)],
            unique=True,
            partialFilterExpression={"entry_type": "reversal"},
            name="uniq_credit_reversal_target",
        ),
    ])
    await _create_indexes(db.chart_of_accounts, [
        IndexModel([("society_id", ASCENDING), ("code", ASCENDING)], unique=True, name="uniq_coa_society_code"),
        IndexModel([("society_id", ASCENDING), ("parent_account_id", ASCENDING), ("is_active", ASCENDING)], name="idx_coa_society_parent_active"),
        IndexModel([("society_id", ASCENDING), ("account_group", ASCENDING), ("is_active", ASCENDING)], name="idx_coa_society_group_active"),
    ])
    await _create_indexes(db.accounting_periods, [
        IndexModel([("society_id", ASCENDING), ("financial_year", ASCENDING)], unique=True, name="uniq_acc_period_society_fy"),
        IndexModel([("society_id", ASCENDING), ("start_date", ASCENDING), ("end_date", ASCENDING), ("status", ASCENDING)], name="idx_acc_period_society_dates_status"),
    ])
    await _create_indexes(db.society_accounting_configs, [
        IndexModel([("society_id", ASCENDING)], unique=True, name="uniq_acc_cfg_society"),
    ])
    await _create_indexes(db.society_accounting_mappings, [
        IndexModel([("society_id", ASCENDING), ("event_key", ASCENDING)], unique=True, name="uniq_acc_map_society_event"),
    ])
    await _create_indexes(db.bank_accounts, [
        IndexModel([("society_id", ASCENDING), ("account_display_name", ASCENDING)], unique=True, name="uniq_bank_acc_society_name"),
        IndexModel([("society_id", ASCENDING), ("is_active", ASCENDING), ("is_primary", ASCENDING)], name="idx_bank_acc_society_active"),
    ])
    await _create_indexes(db.opening_balance_drafts, [
        IndexModel([("society_id", ASCENDING), ("idempotency_key", ASCENDING)], unique=True, name="uniq_ob_draft_society_idempotency"),
        IndexModel([("society_id", ASCENDING), ("status", ASCENDING), ("go_live_date", ASCENDING)], name="idx_ob_draft_society_status"),
        IndexModel([("society_id", ASCENDING), ("journal_entry_id", ASCENDING)], name="idx_ob_draft_society_je"),
        IndexModel(
            [("society_id", ASCENDING), ("status", ASCENDING)],
            unique=True,
            partialFilterExpression={"status": "Posted"},
            name="uniq_ob_draft_society_posted",
        ),
    ])
    await _create_indexes(db.journal_entries, [
        IndexModel(
            [("society_id", ASCENDING), ("financial_year", ASCENDING), ("voucher_no", ASCENDING)],
            unique=True,
            partialFilterExpression={"voucher_no": {"$type": "string"}},
            name="uniq_je_society_fy_voucher",
        ),
        IndexModel(
            [("society_id", ASCENDING), ("idempotency_key", ASCENDING)],
            unique=True,
            partialFilterExpression={"idempotency_key": {"$type": "string"}},
            name="uniq_je_society_idempotency",
        ),
        IndexModel(
            [("society_id", ASCENDING), ("source_module", ASCENDING), ("source_id", ASCENDING), ("voucher_type", ASCENDING)],
            unique=True,
            partialFilterExpression={"source_id": {"$type": "objectId"}},
            name="uniq_je_society_source",
        ),
        IndexModel([("society_id", ASCENDING), ("status", ASCENDING), ("journal_date", ASCENDING)], name="idx_je_society_status_date"),
    ])
    await _create_indexes(db.accounting_transactions, [
        IndexModel(
            [("society_id", ASCENDING), ("journal_entry_id", ASCENDING), ("line_index", ASCENDING)],
            unique=True,
            name="uniq_acc_tx_society_je_line",
        ),
        IndexModel([("society_id", ASCENDING), ("journal_entry_id", ASCENDING)], name="idx_acc_tx_society_je"),
        IndexModel([("society_id", ASCENDING), ("account_id", ASCENDING), ("entry_date", ASCENDING)], name="idx_acc_tx_society_acc_date"),
        IndexModel([("society_id", ASCENDING), ("financial_year", ASCENDING), ("account_id", ASCENDING)], name="idx_acc_tx_society_fy_acc"),
    ])
    await _create_indexes(db.vendor_invoices, [
        IndexModel([("society_id", ASCENDING), ("vendor_id", ASCENDING), ("invoice_no", ASCENDING)], unique=True, name="uniq_vi_society_vendor_invno"),
        IndexModel([("society_id", ASCENDING), ("idempotency_key", ASCENDING)], unique=True, name="uniq_vi_society_idempotency"),
        IndexModel([("society_id", ASCENDING), ("status", ASCENDING), ("invoice_date", ASCENDING)], name="idx_vi_society_status_date"),
    ])
    await _create_indexes(db.income_expenses, [
        IndexModel([("society_id", ASCENDING), ("idempotency_key", ASCENDING)], unique=True, name="uniq_ie_society_idempotency"),
        IndexModel([("society_id", ASCENDING), ("entry_type", ASCENDING), ("status", ASCENDING), ("entry_date", ASCENDING)], name="idx_ie_society_type_status_date"),
        IndexModel([("society_id", ASCENDING), ("vendor_invoice_id", ASCENDING)], name="idx_ie_society_vendor_invoice"),
    ])
