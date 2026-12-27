from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock
from bson import ObjectId
from bson.decimal128 import Decimal128
from fastapi.testclient import TestClient
import pytest

from app.core.rbac import (
    ROLE_ACCOUNTANT,
    ROLE_COMMITTEE_MEMBER,
    ROLE_PLATFORM_ADMIN,
    ROLE_RESIDENT,
    ROLE_SOCIETY_ADMIN,
    ROLE_STAFF,
)
from app.core.security import create_access_token
from app.main import app
from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingMappingBulkUpdateRequest,
    AccountingMappingItemInput,
    AccountingPeriodCreateRequest,
    BankAccountCreateRequest,
    MakerCheckerConfig,
    MakerCheckerOperationPolicy,
    OpeningBalanceDraftRequest,
    OpeningBalanceLineInput,
    SocietyAccountingConfigUpdateRequest,
)
from app.schemas.journal import JournalDraftCreateRequest, JournalDraftUpdateRequest, JournalLineInput
from app.services.accounting_foundation_service import (
    create_account,
    create_bank_account,
    create_opening_balance_draft,
    create_period,
    seed_system_control_accounts,
    update_accounting_config,
    update_accounting_mappings,
)
from app.services.journal_posting_service import (
    approve_and_post_journal,
    approve_and_post_opening_balance,
    create_journal_draft,
    post_eligible_journal,
    post_journal_entry,
    reject_journal,
    reverse_journal_entry,
    submit_journal_for_approval,
    update_journal_draft,
)
from app.services.society_structure_service import DuplicateResourceError


class _InMemoryCursor:
    def __init__(self, docs):
        self._docs = list(docs)

    def sort(self, field, direction=1):
        self._docs.sort(key=lambda d: str(d.get(field, "")), reverse=(direction < 0))
        return self

    async def to_list(self, length=None):
        return list(self._docs[:length] if length else self._docs)


class _InMemoryCollection:
    def __init__(self, unique_fields=()):
        self.docs = []
        self.unique_fields = unique_fields

    def _match(self, doc, filt):
        for k, v in filt.items():
            val = doc.get(k)
            if isinstance(v, dict):
                if "$ne" in v and val == v["$ne"]:
                    return False
                if "$lte" in v and not (val is not None and val <= v["$lte"]):
                    return False
                if "$gte" in v and not (val is not None and val >= v["$gte"]):
                    return False
            elif val != v:
                return False
        return True

    async def find_one(self, filt, session=None):
        for d in self.docs:
            if self._match(d, filt):
                return dict(d)
        return None

    def find(self, filt=None, session=None):
        filt = filt or {}
        return _InMemoryCursor([dict(d) for d in self.docs if self._match(d, filt)])

    async def count_documents(self, filt, session=None):
        return sum(1 for d in self.docs if self._match(d, filt))

    async def insert_one(self, doc, session=None):
        for uf in self.unique_fields:
            if all(k in doc and doc[k] is not None for k in uf):
                for existing in self.docs:
                    if all(existing.get(k) == doc.get(k) for k in uf):
                        from pymongo.errors import DuplicateKeyError
                        raise DuplicateKeyError("dup")
        new_doc = dict(doc)
        new_doc.setdefault("_id", ObjectId())
        self.docs.append(new_doc)
        res = MagicMock()
        res.inserted_id = new_doc["_id"]
        return res

    async def update_one(self, filt, upd, upsert=False, session=None):
        for idx, d in enumerate(self.docs):
            if self._match(d, filt):
                if "$set" in upd:
                    self.docs[idx].update(upd["$set"])
                return MagicMock(modified_count=1)
        if upsert:
            new_doc = dict(filt)
            if "$set" in upd:
                new_doc.update(upd["$set"])
            new_doc.setdefault("_id", ObjectId())
            self.docs.append(new_doc)
            return MagicMock(modified_count=1)
        return MagicMock(modified_count=0)

    async def update_many(self, filt, upd, session=None):
        count = 0
        for idx, d in enumerate(self.docs):
            if self._match(d, filt):
                if "$set" in upd:
                    self.docs[idx].update(upd["$set"])
                count += 1
        return MagicMock(modified_count=count)

    async def find_one_and_update(self, filt, upd, upsert=False, return_document=None, session=None):
        for idx, d in enumerate(self.docs):
            if self._match(d, filt):
                if "$inc" in upd:
                    for k, v in upd["$inc"].items():
                        self.docs[idx][k] = self.docs[idx].get(k, 0) + v
                if "$set" in upd:
                    self.docs[idx].update(upd["$set"])
                return dict(self.docs[idx])
        if upsert:
            new_doc = dict(filt)
            if "$inc" in upd:
                for k, v in upd["$inc"].items():
                    new_doc[k] = v
            if "$set" in upd:
                new_doc.update(upd["$set"])
            self.docs.append(new_doc)
            return dict(new_doc)
        return None


def _make_db():
    db = MagicMock()
    db.chart_of_accounts = _InMemoryCollection(unique_fields=[("society_id", "code")])
    db.accounting_periods = _InMemoryCollection(unique_fields=[("society_id", "financial_year")])
    db.society_accounting_configs = _InMemoryCollection(unique_fields=[("society_id",)])
    db.society_accounting_mappings = _InMemoryCollection(unique_fields=[("society_id", "event_key")])
    db.bank_accounts = _InMemoryCollection(unique_fields=[("society_id", "account_display_name")])
    db.opening_balance_drafts = _InMemoryCollection(unique_fields=[("society_id", "idempotency_key")])
    db.journal_entries = _InMemoryCollection(
        unique_fields=[
            ("society_id", "financial_year", "voucher_no"),
            ("society_id", "idempotency_key"),
            ("society_id", "source_module", "source_id", "voucher_type"),
        ]
    )
    db.accounting_transactions = _InMemoryCollection()
    db.counters = _InMemoryCollection(unique_fields=[("_id",)])
    db.bills = _InMemoryCollection()
    db.revoked_tokens = _InMemoryCollection()
    db.audit_logs = _InMemoryCollection()
    return db


async def _setup_ready_society(db, soc_id: ObjectId, *, maker_checker_enabled: bool = False):
    controls = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_id)}
    inc_m = await create_account(
        db, soc_id,
        AccountCreateRequest(code="INC-MNT", name="Maintenance Income", account_group="Income", account_type="Operating Income", normal_balance="Credit"),
    )
    inc_i = await create_account(
        db, soc_id,
        AccountCreateRequest(code="INC-INT", name="Interest Income", account_group="Income", account_type="Operating Income", normal_balance="Credit"),
    )
    liab_ap = await create_account(
        db, soc_id,
        AccountCreateRequest(code="LIAB-AP", name="Vendor Payable", account_group="Liability", account_type="Current Liability", normal_balance="Credit"),
    )
    exp_rep = await create_account(
        db, soc_id,
        AccountCreateRequest(code="EXP-REP", name="Repairs Expense", account_group="Expense", account_type="Operating Expense", normal_balance="Debit"),
    )
    exp_sec = await create_account(
        db, soc_id,
        AccountCreateRequest(code="EXP-SEC", name="Security Expense", account_group="Expense", account_type="Operating Expense", normal_balance="Debit"),
    )
    await create_period(
        db, soc_id,
        AccountingPeriodCreateRequest(financial_year="2026-2027", start_date=date(2026, 4, 1), end_date=date(2027, 3, 31)),
    )
    await update_accounting_mappings(
        db, soc_id,
        AccountingMappingBulkUpdateRequest(mappings=[
            AccountingMappingItemInput(event_key="maintenance_income", coa_account_id=inc_m["id"]),
            AccountingMappingItemInput(event_key="interest_income", coa_account_id=inc_i["id"]),
            AccountingMappingItemInput(event_key="member_receivables_control", coa_account_id=controls["member_receivables_control"]["id"]),
            AccountingMappingItemInput(event_key="advance_credit_liability", coa_account_id=controls["advance_credit_liability"]["id"]),
            AccountingMappingItemInput(event_key="cash", coa_account_id=controls["cash"]["id"]),
            AccountingMappingItemInput(event_key="bank", coa_account_id=controls["bank"]["id"]),
            AccountingMappingItemInput(event_key="vendor_payable", coa_account_id=liab_ap["id"]),
        ]),
    )
    await create_bank_account(
        db, soc_id,
        BankAccountCreateRequest(
            account_display_name="Primary HDFC",
            bank_name="HDFC",
            account_holder_name="Alpha CHS",
            account_number="1234567890",
            coa_account_id=controls["bank"]["id"],
            is_primary=True,
        ),
    )
    await update_accounting_config(
        db, soc_id,
        SocietyAccountingConfigUpdateRequest(
            accounting_enabled=True,
            accounting_go_live_date=date(2026, 4, 1),
            accounting_basis="Accrual",
            maker_checker=MakerCheckerConfig(
                manual_journals=MakerCheckerOperationPolicy(enabled=maker_checker_enabled, require_distinct_approver=True)
            ),
        ),
    )
    return controls, inc_m, liab_ap, exp_rep, exp_sec


@pytest.mark.asyncio
async def test_journal_validation_immutability_idempotency_and_reversals():
    db = _make_db()
    soc_a = ObjectId()
    soc_b = ObjectId()

    # Disabled society rejected
    with pytest.raises(ValueError, match="disabled"):
        await post_journal_entry(
            db,
            society_id=soc_a,
            voucher_type="Journal",
            journal_date=date(2026, 4, 10),
            narration="Should fail",
            lines=[],
        )

    controls_a, _, liab_ap, exp_rep, exp_sec = await _setup_ready_society(db, soc_a, maker_checker_enabled=False)
    _, _, _, exp_b, _ = await _setup_ready_society(db, soc_b, maker_checker_enabled=False)

    # Zero/negative/both-side invalid lines rejected by Pydantic
    with pytest.raises(ValueError):
        JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("0.00"), credit=Decimal("0.00"))
    with pytest.raises(ValueError):
        JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("-10.00"))
    with pytest.raises(ValueError):
        JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("10.00"), credit=Decimal("10.00"))

    # Unbalanced journal rejected
    with pytest.raises(ValueError, match="must balance"):
        await post_journal_entry(
            db,
            society_id=soc_a,
            voucher_type="Journal",
            journal_date=date(2026, 4, 10),
            narration="Unbalanced",
            lines=[
                JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("100.00")),
                JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("90.00")),
            ],
        )

    # Cross-society account rejected
    with pytest.raises(ValueError, match="outside this society"):
        await post_journal_entry(
            db,
            society_id=soc_a,
            voucher_type="Journal",
            journal_date=date(2026, 4, 10),
            narration="Cross society",
            lines=[
                JournalLineInput(coa_account_id=exp_b["id"], debit=Decimal("100.00")),
                JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("100.00")),
            ],
        )

    # Protected control account rejected on ordinary manual journal
    with pytest.raises(PermissionError, match="Protected control account"):
        await post_journal_entry(
            db,
            society_id=soc_a,
            voucher_type="Journal",
            journal_date=date(2026, 4, 10),
            narration="Touch control",
            lines=[
                JournalLineInput(coa_account_id=controls_a["bank"]["id"], debit=Decimal("100.00")),
                JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("100.00")),
            ],
        )

    # Out-of-period date rejected
    with pytest.raises(ValueError, match="No Open accounting period"):
        await post_journal_entry(
            db,
            society_id=soc_a,
            voucher_type="Journal",
            journal_date=date(2028, 4, 10),
            narration="No period",
            lines=[
                JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("100.00")),
                JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("100.00")),
            ],
        )

    # Valid Draft -> Direct Post (Decimal128 + Idempotency)
    draft = await create_journal_draft(
        db,
        soc_a,
        JournalDraftCreateRequest(
            idempotency_key="je-draft-001",
            voucher_type="Journal",
            journal_date=date(2026, 4, 15),
            narration="Accrue repairs",
            lines=[
                JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("1250.50")),
                JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("1250.50")),
            ],
        ),
        actor="admin1",
    )
    posted = await post_eligible_journal(db, soc_a, draft["id"], actor="admin1")
    assert posted["status"] == "Posted"
    assert posted["voucher_no"] == "JV-2027-0001"
    raw_je = await db.journal_entries.find_one({"_id": ObjectId(posted["id"])})
    assert isinstance(raw_je["total_debit"], Decimal128)
    assert raw_je["total_debit"].to_decimal() == Decimal("1250.50")

    # Idempotent retry returns same posted journal without incrementing counter
    retried = await create_journal_draft(
        db,
        soc_a,
        JournalDraftCreateRequest(
            idempotency_key="je-draft-001",
            voucher_type="Journal",
            journal_date=date(2026, 4, 15),
            narration="Accrue repairs",
            lines=[
                JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("1250.50")),
                JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("1250.50")),
            ],
        ),
        actor="admin1",
    )
    assert retried["id"] == posted["id"]
    assert retried["voucher_no"] == "JV-2027-0001"

    # Immutability: Posted journal cannot be edited
    with pytest.raises(ValueError, match="Immutable"):
        await update_journal_draft(db, soc_a, posted["id"], JournalDraftUpdateRequest(narration="Tamper"))

    # Reversal swaps Dr/Cr and prevents duplicate reversals
    rev = await reverse_journal_entry(
        db, soc_a, posted["id"], idempotency_key="rev-je-001", reason="Wrong expense head", actor="admin1"
    )
    assert rev["voucher_type"] == "Reversal"
    assert rev["reverses_journal_id"] == posted["id"]
    assert rev["lines"][0]["credit"] == "1250.50"
    assert rev["lines"][1]["debit"] == "1250.50"

    with pytest.raises(DuplicateResourceError, match="already been reversed"):
        await reverse_journal_entry(
            db, soc_a, posted["id"], idempotency_key="rev-je-002", reason="Second rev", actor="admin1"
        )


@pytest.mark.asyncio
async def test_maker_checker_and_opening_balance_safeguards():
    db = _make_db()
    soc_a = ObjectId()
    controls, _, liab_ap, exp_rep, _ = await _setup_ready_society(db, soc_a, maker_checker_enabled=True)

    draft = await create_journal_draft(
        db,
        soc_a,
        JournalDraftCreateRequest(
            idempotency_key="mc-je-0001",
            voucher_type="Journal",
            journal_date=date(2026, 4, 20),
            narration="Needs approval",
            lines=[
                JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("500.00")),
                JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("500.00")),
            ],
        ),
        actor="maker_user",
    )
    # Direct post blocked when maker-checker required
    with pytest.raises(PermissionError, match="Maker-checker approval is required"):
        await post_eligible_journal(db, soc_a, draft["id"], actor="maker_user")

    submitted = await submit_journal_for_approval(db, soc_a, draft["id"], actor="maker_user")
    assert submitted["status"] == "Pending_Approval"

    # Self-approval rejected
    with pytest.raises(PermissionError, match="prohibits approving your own"):
        await approve_and_post_journal(db, soc_a, draft["id"], actor="maker_user")

    # Distinct approver succeeds
    approved = await approve_and_post_journal(db, soc_a, draft["id"], actor="checker_user")
    assert approved["status"] == "Posted"
    assert approved["approved_by"] == "checker_user"

    # Rejected draft never writes accounting_transactions
    rej_draft = await create_journal_draft(
        db,
        soc_a,
        JournalDraftCreateRequest(
            idempotency_key="mc-je-rej-1",
            voucher_type="Journal",
            journal_date=date(2026, 4, 21),
            narration="To reject",
            lines=[
                JournalLineInput(coa_account_id=exp_rep["id"], debit=Decimal("300.00")),
                JournalLineInput(coa_account_id=liab_ap["id"], credit=Decimal("300.00")),
            ],
        ),
        actor="maker_user",
    )
    await submit_journal_for_approval(db, soc_a, rej_draft["id"], actor="maker_user")
    rej = await reject_journal(db, soc_a, rej_draft["id"], "Missing invoice", actor="checker_user")
    assert rej["status"] == "Rejected"
    assert await db.accounting_transactions.count_documents({"journal_entry_id": ObjectId(rej_draft["id"])}) == 0

    # Opening balance blocked if unreconciled historical bills exist
    await db.bills.insert_one({"_id": ObjectId(), "society_id": soc_a, "balance_reconciled": False})
    ob = await create_opening_balance_draft(
        db,
        soc_a,
        OpeningBalanceDraftRequest(
            idempotency_key="ob-44b1-001",
            go_live_date=date(2026, 4, 1),
            supporting_reference="Audited BS FY25-26",
            lines=[
                OpeningBalanceLineInput(coa_account_id=controls["bank"]["id"], debit=Decimal("10000.00")),
                OpeningBalanceLineInput(coa_account_id=liab_ap["id"], credit=Decimal("10000.00")),
            ],
        ),
        actor="admin1",
    )
    with pytest.raises(ValueError, match="unreconciled historical bills"):
        await approve_and_post_opening_balance(
            db, soc_a, ob["id"], idempotency_key="ob-post-001", actor="admin2"
        )

    # Clear unreconciled flag -> Opening balance posts & prevents second OB posting
    await db.bills.update_many({"society_id": soc_a}, {"$set": {"balance_reconciled": True}})
    ob_posted = await approve_and_post_opening_balance(
        db, soc_a, ob["id"], idempotency_key="ob-post-001", actor="admin2"
    )
    assert ob_posted["status"] == "Posted"
    assert ob_posted["journal_entry_id"] is not None

    ob2 = await create_opening_balance_draft(
        db,
        soc_a,
        OpeningBalanceDraftRequest(
            idempotency_key="ob-44b1-002",
            go_live_date=date(2026, 4, 1),
            supporting_reference="Second OB",
            lines=[
                OpeningBalanceLineInput(coa_account_id=controls["bank"]["id"], debit=Decimal("500.00")),
                OpeningBalanceLineInput(coa_account_id=liab_ap["id"], credit=Decimal("500.00")),
            ],
        ),
    )
    with pytest.raises(DuplicateResourceError, match="already been posted"):
        await approve_and_post_opening_balance(db, soc_a, ob2["id"], idempotency_key="ob-post-002", actor="admin2")


@pytest.mark.asyncio
async def test_phase44b1_rbac_and_http_lifecycle(monkeypatch):
    soc_a = ObjectId()
    fake_db = _make_db()
    _, _, liab_ap, exp_rep, _ = await _setup_ready_society(fake_db, soc_a, maker_checker_enabled=True)
    monkeypatch.setattr("app.api.v1.accounting.get_db", lambda: fake_db)
    monkeypatch.setattr("app.core.security.get_db", lambda: fake_db)

    def _hdrs(role: str, user: str, soc_id: str | None = None):
        tok = create_access_token(subject=user, role=role, society_id=soc_id)
        return {"Authorization": f"Bearer {tok}"}

    client = TestClient(app)
    admin_maker = _hdrs(ROLE_SOCIETY_ADMIN, "admin_maker", str(soc_a))
    admin_checker = _hdrs(ROLE_SOCIETY_ADMIN, "admin_checker", str(soc_a))
    acct_ro = _hdrs(ROLE_ACCOUNTANT, "acct1", str(soc_a))
    comm_ro = _hdrs(ROLE_COMMITTEE_MEMBER, "comm1", str(soc_a))
    resident = _hdrs(ROLE_RESIDENT, "res1", str(soc_a))
    staff = _hdrs(ROLE_STAFF, "stf1", str(soc_a))
    pa_none = _hdrs(ROLE_PLATFORM_ADMIN, "pa1", None)

    assert client.get("/api/v1/accounting/journals", headers=pa_none).status_code == 403
    assert client.get("/api/v1/accounting/journals", headers=resident).status_code == 403
    assert client.get("/api/v1/accounting/journals", headers=staff).status_code == 403
    assert client.get("/api/v1/accounting/journals", headers=acct_ro).status_code == 200
    assert client.get("/api/v1/accounting/journals", headers=comm_ro).status_code == 200

    # Accountant cannot create, approve, or reverse
    assert client.post(
        "/api/v1/accounting/journals",
        headers=acct_ro,
        json={
            "idempotency_key": "http-acct-ro",
            "journal_date": "2026-04-12",
            "narration": "Test",
            "lines": [
                {"coa_account_id": exp_rep["id"], "debit": "100.00"},
                {"coa_account_id": liab_ap["id"], "credit": "100.00"},
            ],
        },
    ).status_code == 403

    cr = client.post(
        "/api/v1/accounting/journals",
        headers=admin_maker,
        json={
            "idempotency_key": "http-je-0001",
            "journal_date": "2026-04-12",
            "narration": "HTTP lifecycle",
            "lines": [
                {"coa_account_id": exp_rep["id"], "debit": "250.00"},
                {"coa_account_id": liab_ap["id"], "credit": "250.00"},
            ],
        },
    )
    assert cr.status_code == 201
    je_id = cr.json()["id"]

    assert client.post(f"/api/v1/accounting/journals/{je_id}/submit", headers=admin_maker).status_code == 200
    assert client.post(f"/api/v1/accounting/journals/{je_id}/approve", headers=admin_maker).status_code == 403
    assert client.post(f"/api/v1/accounting/journals/{je_id}/approve", headers=acct_ro).status_code == 403
    ap = client.post(f"/api/v1/accounting/journals/{je_id}/approve", headers=admin_checker)
    assert ap.status_code == 200
    assert ap.json()["status"] == "Posted"

    assert client.post(
        f"/api/v1/accounting/journals/{je_id}/reverse",
        headers=acct_ro,
        json={"idempotency_key": "http-rev-ro", "reason": "RO test"},
    ).status_code == 403
    rv = client.post(
        f"/api/v1/accounting/journals/{je_id}/reverse",
        headers=admin_checker,
        json={"idempotency_key": "http-rev-ok", "reason": "Correcting"},
    )
    assert rv.status_code == 200
    assert rv.json()["voucher_type"] == "Reversal"
