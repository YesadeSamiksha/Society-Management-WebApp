from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock
from bson import ObjectId
from fastapi.testclient import TestClient
import pytest

from app.core.rbac import (
    ROLE_ACCOUNTANT,
    ROLE_COMMITTEE_MEMBER,
    ROLE_PLATFORM_ADMIN,
    ROLE_RESIDENT,
    ROLE_SOCIETY_ADMIN,
    ROLE_STAFF,
    AuthContext,
    permissions_for_role,
)
from app.core.security import create_access_token
from app.main import app
from app.schemas.accounting import (
    AccountCreateRequest,
    AccountingMappingBulkUpdateRequest,
    AccountingMappingItemInput,
    AccountingPeriodCreateRequest,
    AccountingPeriodUpdateRequest,
    AccountUpdateRequest,
    BankAccountCreateRequest,
    MakerCheckerConfig,
    MakerCheckerOperationPolicy,
    OpeningBalanceDraftRequest,
    OpeningBalanceLineInput,
    SocietyAccountingConfigUpdateRequest,
    TaxConfigMetadata,
)
from app.services.accounting_foundation_service import (
    compute_accounting_readiness,
    create_account,
    create_bank_account,
    create_opening_balance_draft,
    create_period,
    get_accounting_config,
    list_accounts,
    seed_system_control_accounts,
    update_account,
    update_accounting_config,
    update_accounting_mappings,
    update_period,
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
            if k == "$ne":
                continue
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

    async def insert_one(self, doc, session=None):
        for uf in self.unique_fields:
            if all(k in doc for k in uf):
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


def _make_db():
    db = MagicMock()
    db.chart_of_accounts = _InMemoryCollection(unique_fields=[("society_id", "code")])
    db.accounting_periods = _InMemoryCollection(unique_fields=[("society_id", "financial_year")])
    db.society_accounting_configs = _InMemoryCollection(unique_fields=[("society_id",)])
    db.society_accounting_mappings = _InMemoryCollection(unique_fields=[("society_id", "event_key")])
    db.bank_accounts = _InMemoryCollection(unique_fields=[("society_id", "account_display_name")])
    db.opening_balance_drafts = _InMemoryCollection(unique_fields=[("society_id", "idempotency_key")])
    db.revoked_tokens = _InMemoryCollection()
    db.audit_logs = _InMemoryCollection()
    return db


@pytest.mark.asyncio
async def test_coa_uniqueness_hierarchy_protection_and_isolation():
    db = _make_db()
    soc_a = ObjectId()
    soc_b = ObjectId()

    parent_a = await create_account(
        db,
        soc_a,
        AccountCreateRequest(
            code="INC-ROOT",
            name="Operating Income",
            account_group="Income",
            account_type="Operating Income",
            normal_balance="Credit",
        ),
    )
    child_a = await create_account(
        db,
        soc_a,
        AccountCreateRequest(
            code="INC-MAINT",
            name="Maintenance Charges Income",
            account_group="Income",
            account_type="Operating Income",
            normal_balance="Credit",
            parent_account_id=parent_a["id"],
        ),
    )

    # Duplicate code within society rejected
    with pytest.raises(DuplicateResourceError):
        await create_account(
            db,
            soc_a,
            AccountCreateRequest(
                code="INC-MAINT",
                name="Duplicate",
                account_group="Income",
                account_type="Operating Income",
                normal_balance="Credit",
            ),
        )

    # Same code in Society B is allowed and isolated
    acc_b = await create_account(
        db,
        soc_b,
        AccountCreateRequest(
            code="INC-MAINT",
            name="Society B Maintenance Income",
            account_group="Income",
            account_type="Operating Income",
            normal_balance="Credit",
        ),
    )
    assert len(await list_accounts(db, soc_a)) == 2
    assert len(await list_accounts(db, soc_b)) == 1

    # Cross-society parent reference rejected
    with pytest.raises(ValueError, match="Parent account not found"):
        await create_account(
            db,
            soc_a,
            AccountCreateRequest(
                code="INC-OTHER",
                name="Cross Parent",
                account_group="Income",
                account_type="Operating Income",
                normal_balance="Credit",
                parent_account_id=acc_b["id"],
            ),
        )

    # Circular hierarchy rejected
    with pytest.raises(ValueError, match="Circular"):
        await update_account(db, soc_a, parent_a["id"], AccountUpdateRequest(parent_account_id=child_a["id"]))

    # Cannot deactivate parent with active child
    with pytest.raises(ValueError, match="active child"):
        await update_account(db, soc_a, parent_a["id"], AccountUpdateRequest(is_active=False))

    # Protected system control account safeguards
    controls = await seed_system_control_accounts(db, soc_a)
    assert len(controls) == 6
    with pytest.raises(DuplicateResourceError):
        await create_account(
            db,
            soc_a,
            AccountCreateRequest(
                code="DUP-AR",
                name="Dup AR",
                account_group="Asset",
                account_type="Control Account",
                normal_balance="Debit",
                is_system_account=True,
                is_protected_control=True,
                control_role="member_receivables_control",
            ),
        )
    with pytest.raises(ValueError, match="Protected or system accounts"):
        await update_account(db, soc_a, controls[0]["id"], AccountUpdateRequest(is_active=False))


@pytest.mark.asyncio
async def test_periods_mappings_readiness_bank_masking_and_opening_balance():
    db = _make_db()
    soc_a = ObjectId()
    soc_b = ObjectId()

    # Period overlap & closed period protection
    p1 = await create_period(
        db,
        soc_a,
        AccountingPeriodCreateRequest(
            financial_year="2026-2027",
            start_date=date(2026, 4, 1),
            end_date=date(2027, 3, 31),
        ),
    )
    with pytest.raises(ValueError, match="overlaps"):
        await create_period(
            db,
            soc_a,
            AccountingPeriodCreateRequest(
                financial_year="2026-Q4",
                start_date=date(2027, 1, 1),
                end_date=date(2027, 6, 30),
            ),
        )
    # Manually mark closed to verify reopening prevention
    await db.accounting_periods.update_one({"_id": ObjectId(p1["id"])}, {"$set": {"status": "Closed"}})
    with pytest.raises(PermissionError, match="Closed"):
        await update_period(db, soc_a, p1["id"], AccountingPeriodUpdateRequest(financial_year="2026-2027-REV"))
    await db.accounting_periods.update_one({"_id": ObjectId(p1["id"])}, {"$set": {"status": "Open"}})

    # Disabled config default
    cfg_init = await get_accounting_config(db, soc_a)
    assert cfg_init["accounting_enabled"] is False
    assert cfg_init["accounting_configuration_status"] == "Disabled"

    # Seed controls + operational accounts
    controls = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_a)}
    inc_maint = await create_account(
        db, soc_a,
        AccountCreateRequest(code="INC-MNT", name="Maintenance Income", account_group="Income", account_type="Operating Income", normal_balance="Credit"),
    )
    inc_int = await create_account(
        db, soc_a,
        AccountCreateRequest(code="INC-INT", name="Interest Income", account_group="Income", account_type="Operating Income", normal_balance="Credit"),
    )
    liab_ap = await create_account(
        db, soc_a,
        AccountCreateRequest(code="LIAB-AP", name="Vendor Payable", account_group="Liability", account_type="Current Liability", normal_balance="Credit"),
    )
    exp_gen = await create_account(
        db, soc_a,
        AccountCreateRequest(code="EXP-GEN", name="General Expense", account_group="Expense", account_type="Operating Expense", normal_balance="Debit"),
    )
    inactive_inc = await create_account(
        db, soc_a,
        AccountCreateRequest(code="INC-OLD", name="Old Income", account_group="Income", account_type="Operating Income", normal_balance="Credit"),
    )
    await update_account(db, soc_a, inactive_inc["id"], AccountUpdateRequest(is_active=False))

    # Incompatible mapping & inactive account rejected
    with pytest.raises(ValueError, match="incompatible"):
        await update_accounting_mappings(
            db, soc_a,
            AccountingMappingBulkUpdateRequest(mappings=[AccountingMappingItemInput(event_key="maintenance_income", coa_account_id=liab_ap["id"])]),
        )
    with pytest.raises(ValueError, match="Inactive"):
        await update_accounting_mappings(
            db, soc_a,
            AccountingMappingBulkUpdateRequest(mappings=[AccountingMappingItemInput(event_key="maintenance_income", coa_account_id=inactive_inc["id"])]),
        )

    # Valid mappings
    await update_accounting_mappings(
        db, soc_a,
        AccountingMappingBulkUpdateRequest(mappings=[
            AccountingMappingItemInput(event_key="maintenance_income", coa_account_id=inc_maint["id"]),
            AccountingMappingItemInput(event_key="interest_income", coa_account_id=inc_int["id"]),
            AccountingMappingItemInput(event_key="member_receivables_control", coa_account_id=controls["member_receivables_control"]["id"]),
            AccountingMappingItemInput(event_key="advance_credit_liability", coa_account_id=controls["advance_credit_liability"]["id"]),
            AccountingMappingItemInput(event_key="cash", coa_account_id=controls["cash"]["id"]),
            AccountingMappingItemInput(event_key="bank", coa_account_id=controls["bank"]["id"]),
            AccountingMappingItemInput(event_key="vendor_payable", coa_account_id=liab_ap["id"]),
            AccountingMappingItemInput(event_key="expense_general", coa_account_id=exp_gen["id"]),
        ]),
    )

    # Enable config before bank account -> In_Progress
    cfg_prog = await update_accounting_config(
        db, soc_a,
        SocietyAccountingConfigUpdateRequest(
            accounting_enabled=True,
            accounting_go_live_date=date(2026, 4, 1),
            maker_checker=MakerCheckerConfig(
                manual_journals=MakerCheckerOperationPolicy(enabled=True, require_distinct_approver=True, approval_threshold_amount=Decimal("5000.00"))
            ),
            gst_config=TaxConfigMetadata(enabled=False),
        ),
    )
    assert cfg_prog["accounting_configuration_status"] == "In_Progress"
    assert "at least one active bank_account is required" in cfg_prog["readiness_details"]["missing_requirements"]

    # Bank account masking & cross-society COA rejection
    bank_a = await create_bank_account(
        db, soc_a,
        BankAccountCreateRequest(
            account_display_name="Main HDFC",
            bank_name="HDFC Bank",
            account_holder_name="Alpha CHS",
            account_number="123456789012",
            ifsc_or_routing="HDFC0000123",
            coa_account_id=controls["bank"]["id"],
            opening_balance=Decimal("25000.00"),
        ),
    )
    assert bank_a["masked_account_number"] == "XXXXXXXX9012"
    assert "account_number" not in bank_a
    with pytest.raises(ValueError, match="not found"):
        await create_bank_account(
            db, soc_b,
            BankAccountCreateRequest(
                account_display_name="Cross Bank",
                bank_name="SBI",
                account_holder_name="Beta CHS",
                account_number="9876543210",
                coa_account_id=controls["bank"]["id"],
            ),
        )

    readiness = await compute_accounting_readiness(db, soc_a)
    assert readiness["is_ready"] is True
    assert readiness["configuration_status"] == "Ready"

    # Opening balance draft: unbalanced rejected, balanced accepted as Draft
    with pytest.raises(ValueError, match="must balance"):
        await create_opening_balance_draft(
            db, soc_a,
            OpeningBalanceDraftRequest(
                idempotency_key="ob-unbal-001",
                go_live_date=date(2026, 4, 1),
                supporting_reference="Audited BS FY25-26",
                lines=[
                    OpeningBalanceLineInput(coa_account_id=controls["bank"]["id"], debit=Decimal("25000.00")),
                    OpeningBalanceLineInput(coa_account_id=liab_ap["id"], credit=Decimal("20000.00")),
                ],
            ),
        )
    ob = await create_opening_balance_draft(
        db, soc_a,
        OpeningBalanceDraftRequest(
            idempotency_key="ob-bal-0001",
            go_live_date=date(2026, 4, 1),
            supporting_reference="Audited BS FY25-26",
            lines=[
                OpeningBalanceLineInput(coa_account_id=controls["bank"]["id"], debit=Decimal("25000.00")),
                OpeningBalanceLineInput(coa_account_id=liab_ap["id"], credit=Decimal("25000.00")),
            ],
        ),
    )
    assert ob["status"] == "Draft"
    assert ob["total_debit"] == "25000.00"
    assert ob["total_credit"] == "25000.00"


def test_phase44a_rbac_matrix_and_read_only_roles(monkeypatch):
    soc_a = ObjectId()
    fake_db = _make_db()
    monkeypatch.setattr("app.api.v1.accounting.get_db", lambda: fake_db)
    monkeypatch.setattr("app.core.security.get_db", lambda: fake_db)

    def _headers_for(role: str, flat_ids=None):
        tok = create_access_token(
            subject=f"user-{role}",
            role=role,
            society_id=str(soc_a),
            flat_ids=flat_ids,
        )
        return {"Authorization": f"Bearer {tok}"}

    client = TestClient(app)

    # Accountant & Committee Member: read-only (200 on GET, 403 on POST/PUT)
    for ro_role in (ROLE_ACCOUNTANT, ROLE_COMMITTEE_MEMBER):
        hdrs = _headers_for(ro_role)
        assert client.get("/api/v1/accounting/coa", headers=hdrs).status_code == 200
        assert client.get("/api/v1/accounting/config", headers=hdrs).status_code == 200
        assert client.post(
            "/api/v1/accounting/coa",
            headers=hdrs,
            json={
                "code": "TST-1",
                "name": "Test",
                "account_group": "Expense",
                "account_type": "Operating Expense",
                "normal_balance": "Debit",
            },
        ).status_code == 403

    # Resident & Staff: denied on both read and write
    for denied_role in (ROLE_RESIDENT, ROLE_STAFF):
        hdrs = _headers_for(denied_role, flat_ids=[str(ObjectId())] if denied_role == ROLE_RESIDENT else None)
        assert client.get("/api/v1/accounting/coa", headers=hdrs).status_code == 403
        assert client.get("/api/v1/accounting/config", headers=hdrs).status_code == 403

    # Society Admin: allowed read and write
    admin_hdrs = _headers_for(ROLE_SOCIETY_ADMIN)
    res = client.post(
        "/api/v1/accounting/coa",
        headers=admin_hdrs,
        json={
            "code": "EXP-SEC",
            "name": "Security Expense",
            "account_group": "Expense",
            "account_type": "Operating Expense",
            "normal_balance": "Debit",
        },
    )
    assert res.status_code == 201
    assert res.json()["society_id"] == str(soc_a)


@pytest.mark.asyncio
async def test_phase44a1_accrual_enforcement_and_single_primary_bank_account():
    db = _make_db()
    soc_a = ObjectId()
    soc_b = ObjectId()

    # Disabled society remains backward-compatible even with non-Accrual basis
    cfg_dis = await update_accounting_config(
        db,
        soc_a,
        SocietyAccountingConfigUpdateRequest(accounting_enabled=False, accounting_basis="Cash"),
    )
    assert cfg_dis["accounting_enabled"] is False
    assert cfg_dis["accounting_configuration_status"] == "Disabled"

    # Enabling accounting with Cash or Modified_Accrual must be rejected at schema & service layers
    with pytest.raises(ValueError, match="Only Accrual"):
        SocietyAccountingConfigUpdateRequest(accounting_enabled=True, accounting_basis="Cash")
    with pytest.raises(ValueError, match="Only Accrual"):
        await update_accounting_config(
            db,
            soc_a,
            SocietyAccountingConfigUpdateRequest(accounting_enabled=True),
        )
    # Fix basis to Accrual then try switching to Cash while enabled
    await update_accounting_config(
        db,
        soc_a,
        SocietyAccountingConfigUpdateRequest(accounting_enabled=True, accounting_basis="Accrual"),
    )
    with pytest.raises(ValueError, match="Only Accrual"):
        await update_accounting_config(
            db,
            soc_a,
            SocietyAccountingConfigUpdateRequest(accounting_basis="Modified_Accrual"),
        )

    # Single primary bank account per society (without touching other society's primary)
    ctrl_a = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_a)}
    ctrl_b = {c["control_role"]: c for c in await seed_system_control_accounts(db, soc_b)}

    b1_a = await create_bank_account(
        db,
        soc_a,
        BankAccountCreateRequest(
            account_display_name="Alpha Primary 1",
            bank_name="HDFC",
            account_holder_name="Alpha CHS",
            account_number="111122223333",
            coa_account_id=ctrl_a["bank"]["id"],
            is_primary=True,
        ),
    )
    b1_b = await create_bank_account(
        db,
        soc_b,
        BankAccountCreateRequest(
            account_display_name="Beta Primary",
            bank_name="SBI",
            account_holder_name="Beta CHS",
            account_number="444455556666",
            coa_account_id=ctrl_b["bank"]["id"],
            is_primary=True,
        ),
    )
    b2_a = await create_bank_account(
        db,
        soc_a,
        BankAccountCreateRequest(
            account_display_name="Alpha Primary 2",
            bank_name="ICICI",
            account_holder_name="Alpha CHS",
            account_number="777788889999",
            coa_account_id=ctrl_a["bank"]["id"],
            is_primary=True,
        ),
    )
    assert b2_a["is_primary"] is True
    b1_a_doc = await db.bank_accounts.find_one({"_id": ObjectId(b1_a["id"])})
    b1_b_doc = await db.bank_accounts.find_one({"_id": ObjectId(b1_b["id"])})
    assert b1_a_doc["is_primary"] is False
    assert b1_b_doc["is_primary"] is True


def test_phase44a1_api_endpoints_and_platform_admin_scope(monkeypatch):
    soc_a = ObjectId()
    soc_b = ObjectId()
    fake_db = _make_db()
    monkeypatch.setattr("app.api.v1.accounting.get_db", lambda: fake_db)
    monkeypatch.setattr("app.core.security.get_db", lambda: fake_db)

    def _hdrs(role: str, soc_id: str | None = None):
        tok = create_access_token(subject=f"user-{role}", role=role, society_id=soc_id)
        return {"Authorization": f"Bearer {tok}"}

    client = TestClient(app)

    # 1. Platform Admin without society context -> 403 fail-closed
    pa_no_soc = _hdrs(ROLE_PLATFORM_ADMIN, soc_id=None)
    assert client.get("/api/v1/accounting/coa", headers=pa_no_soc).status_code == 403
    assert client.get("/api/v1/accounting/config", headers=pa_no_soc).status_code == 403
    assert client.get("/api/v1/accounting/readiness", headers=pa_no_soc).status_code == 403
    assert client.get("/api/v1/accounting/bank-accounts", headers=pa_no_soc).status_code == 403

    # 2. Platform Admin with explicit society context -> allowed within that society only
    pa_soc_a = _hdrs(ROLE_PLATFORM_ADMIN, soc_id=str(soc_a))
    seed_res = client.post("/api/v1/accounting/coa/seed-controls", headers=pa_soc_a)
    assert seed_res.status_code == 200
    ctrls = {c["control_role"]: c for c in seed_res.json()}

    # 3. PUT /accounting/config: reject Cash when enabled, accept Accrual
    admin_a = _hdrs(ROLE_SOCIETY_ADMIN, soc_id=str(soc_a))
    admin_b = _hdrs(ROLE_SOCIETY_ADMIN, soc_id=str(soc_b))
    acct_a = _hdrs(ROLE_ACCOUNTANT, soc_id=str(soc_a))
    res_cash = client.put(
        "/api/v1/accounting/config",
        headers=admin_a,
        json={"accounting_enabled": True, "accounting_basis": "Cash"},
    )
    assert res_cash.status_code == 422

    assert client.put(
        "/api/v1/accounting/config",
        headers=admin_a,
        json={"accounting_enabled": True, "accounting_go_live_date": "2026-04-01", "accounting_basis": "Accrual"},
    ).status_code == 200

    # 4. POST & PATCH /accounting/periods/{id}
    p_res = client.post(
        "/api/v1/accounting/periods",
        headers=admin_a,
        json={"financial_year": "2026-2027", "start_date": "2026-04-01", "end_date": "2027-03-31"},
    )
    assert p_res.status_code == 201
    period_id = p_res.json()["id"]
    assert client.patch(
        f"/api/v1/accounting/periods/{period_id}",
        headers=admin_a,
        json={"financial_year": "FY2026-27"},
    ).status_code == 200
    assert client.patch(
        f"/api/v1/accounting/periods/{period_id}",
        headers=admin_b,
        json={"financial_year": "HACK"},
    ).status_code == 404
    assert client.patch(
        f"/api/v1/accounting/periods/{period_id}",
        headers=acct_a,
        json={"financial_year": "RO"},
    ).status_code == 403

    # 5. POST & PATCH /accounting/bank-accounts/{id}
    b1 = client.post(
        "/api/v1/accounting/bank-accounts",
        headers=admin_a,
        json={
            "account_display_name": "Bank One",
            "bank_name": "HDFC",
            "account_holder_name": "Alpha",
            "account_number": "1234567890",
            "coa_account_id": ctrls["bank"]["id"],
            "is_primary": True,
        },
    )
    assert b1.status_code == 201
    b2 = client.post(
        "/api/v1/accounting/bank-accounts",
        headers=admin_a,
        json={
            "account_display_name": "Bank Two",
            "bank_name": "ICICI",
            "account_holder_name": "Alpha",
            "account_number": "9988776655",
            "coa_account_id": ctrls["bank"]["id"],
            "is_primary": False,
        },
    )
    assert b2.status_code == 201
    b2_id = b2.json()["id"]
    assert client.patch(
        f"/api/v1/accounting/bank-accounts/{b2_id}",
        headers=admin_a,
        json={"is_primary": True},
    ).status_code == 200
    banks_list = client.get("/api/v1/accounting/bank-accounts", headers=acct_a).json()
    primaries = [b["id"] for b in banks_list if b["is_primary"]]
    assert primaries == [b2_id]
    assert client.patch(
        f"/api/v1/accounting/bank-accounts/{b2_id}",
        headers=admin_a,
        json={"is_active": False, "is_primary": True},
    ).status_code == 400
    assert client.patch(
        f"/api/v1/accounting/bank-accounts/{b2_id}",
        headers=admin_b,
        json={"bank_name": "Cross"},
    ).status_code == 404

    # 6. PUT /accounting/mappings + GET /accounting/readiness
    inc_m = client.post(
        "/api/v1/accounting/coa",
        headers=admin_a,
        json={"code": "INC-M", "name": "Maint", "account_group": "Income", "account_type": "Operating Income", "normal_balance": "Credit"},
    ).json()
    liab_ap = client.post(
        "/api/v1/accounting/coa",
        headers=admin_a,
        json={"code": "LIAB-AP", "name": "AP", "account_group": "Liability", "account_type": "Current Liability", "normal_balance": "Credit"},
    ).json()
    assert client.put(
        "/api/v1/accounting/mappings",
        headers=admin_a,
        json={"mappings": [{"event_key": "maintenance_income", "coa_account_id": liab_ap["id"]}]},
    ).status_code == 400
    assert client.put(
        "/api/v1/accounting/mappings",
        headers=acct_a,
        json={"mappings": [{"event_key": "maintenance_income", "coa_account_id": inc_m["id"]}]},
    ).status_code == 403
    assert client.put(
        "/api/v1/accounting/mappings",
        headers=admin_a,
        json={"mappings": [{"event_key": "maintenance_income", "coa_account_id": inc_m["id"]}]},
    ).status_code == 200
    rd = client.get("/api/v1/accounting/readiness", headers=acct_a)
    assert rd.status_code == 200
    assert rd.json()["is_ready"] is False

    # 7. POST /accounting/opening-balances/drafts
    ob_bad = client.post(
        "/api/v1/accounting/opening-balances/drafts",
        headers=admin_a,
        json={
            "idempotency_key": "ob-http-bad-1",
            "go_live_date": "2026-04-01",
            "supporting_reference": "Audit Sheet",
            "lines": [
                {"coa_account_id": ctrls["bank"]["id"], "debit": "1000.00"},
                {"coa_account_id": liab_ap["id"], "credit": "900.00"},
            ],
        },
    )
    assert ob_bad.status_code == 400
    ob_ro = client.post(
        "/api/v1/accounting/opening-balances/drafts",
        headers=acct_a,
        json={
            "idempotency_key": "ob-http-ro-1",
            "go_live_date": "2026-04-01",
            "supporting_reference": "Audit Sheet",
            "lines": [
                {"coa_account_id": ctrls["bank"]["id"], "debit": "1000.00"},
                {"coa_account_id": liab_ap["id"], "credit": "1000.00"},
            ],
        },
    )
    assert ob_ro.status_code == 403
    ob_ok = client.post(
        "/api/v1/accounting/opening-balances/drafts",
        headers=admin_a,
        json={
            "idempotency_key": "ob-http-ok-1",
            "go_live_date": "2026-04-01",
            "supporting_reference": "Audit Sheet",
            "lines": [
                {"coa_account_id": ctrls["bank"]["id"], "debit": "1000.00"},
                {"coa_account_id": liab_ap["id"], "credit": "1000.00"},
            ],
        },
    )
    assert ob_ok.status_code == 201
    assert ob_ok.json()["status"] == "Draft"
