from datetime import date, datetime
from decimal import Decimal
import re
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import MoneyDecimal, PyObjectId

AccountGroup = Literal["Asset", "Liability", "Equity", "Income", "Expense"]
NormalBalance = Literal["Debit", "Credit"]
ControlRole = Literal[
    "member_receivables_control",
    "advance_credit_liability",
    "cash",
    "bank",
    "tax_payable",
    "input_tax_credit",
]
PeriodStatus = Literal["Open", "Soft_Closed", "Closed"]
ConfigurationStatus = Literal["Not_Configured", "In_Progress", "Ready", "Disabled"]
AccountingBasis = Literal["Accrual", "Modified_Accrual", "Cash"]
MappingEventKey = Literal[
    "maintenance_income",
    "interest_income",
    "member_receivables_control",
    "advance_credit_liability",
    "cash",
    "bank",
    "vendor_payable",
    "expense_general",
    "tax_payable",
    "input_tax_credit",
]


class AccountCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    account_group: AccountGroup
    account_type: str = Field(..., min_length=2, max_length=64)
    normal_balance: NormalBalance
    parent_account_id: Optional[str] = None
    description: Optional[str] = Field(default=None, max_length=400)
    is_system_account: bool = False
    is_protected_control: bool = False
    control_role: Optional[ControlRole] = None

    @field_validator("code")
    @classmethod
    def _validate_code(cls, v: str) -> str:
        clean = v.strip().upper()
        if not re.match(r"^[A-Z0-9][A-Z0-9_-]{1,31}$", clean):
            raise ValueError("Account code must be 2-32 alphanumeric characters with '-' or '_'.")
        return clean

    @model_validator(mode="after")
    def _validate_control_flags(self):
        if self.control_role is not None and not (self.is_system_account and self.is_protected_control):
            raise ValueError("Control-role accounts must be marked as system and protected control accounts.")
        return self


class AccountUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    account_type: Optional[str] = Field(default=None, min_length=2, max_length=64)
    parent_account_id: Optional[str] = None
    clear_parent_account: bool = False
    description: Optional[str] = Field(default=None, max_length=400)
    is_active: Optional[bool] = None


class AccountResponse(BaseModel):
    id: PyObjectId
    society_id: PyObjectId
    code: str
    name: str
    account_group: AccountGroup
    account_type: str
    normal_balance: NormalBalance
    parent_account_id: Optional[PyObjectId] = None
    description: Optional[str] = None
    is_active: bool
    is_system_account: bool
    is_protected_control: bool
    control_role: Optional[ControlRole] = None
    created_by: Optional[str] = None
    updated_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class AccountingPeriodCreateRequest(BaseModel):
    financial_year: str = Field(..., min_length=4, max_length=20)
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _validate_dates(self):
        if self.start_date >= self.end_date:
            raise ValueError("Period start_date must strictly precede end_date.")
        return self


class AccountingPeriodUpdateRequest(BaseModel):
    financial_year: Optional[str] = Field(default=None, min_length=4, max_length=20)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    status: Optional[PeriodStatus] = None


class AccountingPeriodResponse(BaseModel):
    id: PyObjectId
    society_id: PyObjectId
    financial_year: str
    start_date: date
    end_date: date
    status: PeriodStatus
    closed_by: Optional[str] = None
    closed_at: Optional[datetime] = None
    created_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class MakerCheckerOperationPolicy(BaseModel):
    enabled: bool = False
    require_distinct_approver: bool = True
    approval_threshold_amount: Optional[MoneyDecimal] = Field(default=None, ge=Decimal("0.00"))


class MakerCheckerConfig(BaseModel):
    manual_journals: MakerCheckerOperationPolicy = Field(default_factory=MakerCheckerOperationPolicy)
    vendor_invoices: MakerCheckerOperationPolicy = Field(default_factory=MakerCheckerOperationPolicy)
    expenses: MakerCheckerOperationPolicy = Field(default_factory=MakerCheckerOperationPolicy)
    period_closing: MakerCheckerOperationPolicy = Field(default_factory=MakerCheckerOperationPolicy)
    reversals: MakerCheckerOperationPolicy = Field(default_factory=MakerCheckerOperationPolicy)


class TaxConfigMetadata(BaseModel):
    enabled: bool = False
    registration_number: Optional[str] = Field(default=None, max_length=40)
    effective_from: Optional[date] = None
    configured_rate_percent: Optional[MoneyDecimal] = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    notes: Optional[str] = Field(default=None, max_length=300)


class ReadinessDetailsResponse(BaseModel):
    is_ready: bool
    configuration_status: ConfigurationStatus
    missing_requirements: List[str] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)


class SocietyAccountingConfigUpdateRequest(BaseModel):
    accounting_enabled: Optional[bool] = None
    accounting_go_live_date: Optional[date] = None
    accounting_basis: Optional[AccountingBasis] = None
    control_account_protection_enabled: Optional[bool] = None
    maker_checker: Optional[MakerCheckerConfig] = None
    gst_config: Optional[TaxConfigMetadata] = None
    tds_config: Optional[TaxConfigMetadata] = None

    @model_validator(mode="after")
    def _validate_accrual_when_enabled(self):
        if self.accounting_enabled is True and self.accounting_basis is not None and self.accounting_basis != "Accrual":
            raise ValueError("Only Accrual accounting basis is supported when accounting is enabled.")
        return self


class SocietyAccountingConfigResponse(BaseModel):
    society_id: PyObjectId
    accounting_enabled: bool
    accounting_go_live_date: Optional[date] = None
    accounting_configuration_status: ConfigurationStatus
    accounting_basis: AccountingBasis
    control_account_protection_enabled: bool
    maker_checker: MakerCheckerConfig
    gst_config: TaxConfigMetadata
    tds_config: TaxConfigMetadata
    readiness_details: ReadinessDetailsResponse
    updated_by: Optional[str] = None
    updated_at: Optional[datetime] = None


class AccountingMappingItemInput(BaseModel):
    event_key: MappingEventKey
    coa_account_id: str


class AccountingMappingBulkUpdateRequest(BaseModel):
    mappings: List[AccountingMappingItemInput] = Field(..., min_length=1)


class AccountingMappingResponse(BaseModel):
    id: PyObjectId
    society_id: PyObjectId
    event_key: MappingEventKey
    coa_account_id: PyObjectId
    account_code: str
    account_name: str
    account_group: AccountGroup
    updated_by: Optional[str] = None
    updated_at: datetime


class BankAccountCreateRequest(BaseModel):
    account_display_name: str = Field(..., min_length=2, max_length=100)
    bank_name: str = Field(..., min_length=2, max_length=100)
    account_holder_name: str = Field(..., min_length=2, max_length=120)
    account_number: str = Field(..., min_length=4, max_length=32)
    ifsc_or_routing: Optional[str] = Field(default=None, max_length=24)
    coa_account_id: str
    opening_balance: MoneyDecimal = Field(default=Decimal("0.00"))
    opening_balance_date: Optional[date] = None
    is_primary: bool = False


class BankAccountUpdateRequest(BaseModel):
    account_display_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    bank_name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    account_holder_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    ifsc_or_routing: Optional[str] = Field(default=None, max_length=24)
    is_primary: Optional[bool] = None
    is_active: Optional[bool] = None


class BankAccountResponse(BaseModel):
    id: PyObjectId
    society_id: PyObjectId
    account_display_name: str
    bank_name: str
    account_holder_name: str
    masked_account_number: str
    ifsc_or_routing: Optional[str] = None
    coa_account_id: PyObjectId
    opening_balance: MoneyDecimal
    opening_balance_date: Optional[date] = None
    is_primary: bool
    is_active: bool
    created_by: Optional[str] = None
    updated_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class OpeningBalanceLineInput(BaseModel):
    coa_account_id: str
    debit: MoneyDecimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    credit: MoneyDecimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    narration: Optional[str] = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _validate_side(self):
        if self.debit > Decimal("0.00") and self.credit > Decimal("0.00"):
            raise ValueError("An opening balance line cannot have both debit and credit > 0.")
        if self.debit == Decimal("0.00") and self.credit == Decimal("0.00"):
            raise ValueError("An opening balance line must have either debit > 0 or credit > 0.")
        return self


class OpeningBalanceDraftRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    go_live_date: date
    supporting_reference: str = Field(..., min_length=3, max_length=150)
    notes: Optional[str] = Field(default=None, max_length=400)
    lines: List[OpeningBalanceLineInput] = Field(..., min_length=2)


class OpeningBalanceLineResponse(BaseModel):
    coa_account_id: PyObjectId
    account_code: str
    account_name: str
    debit: MoneyDecimal
    credit: MoneyDecimal
    narration: Optional[str] = None


class OpeningBalanceDraftResponse(BaseModel):
    id: PyObjectId
    society_id: PyObjectId
    idempotency_key: str
    go_live_date: date
    supporting_reference: str
    notes: Optional[str] = None
    status: Literal["Draft", "Posted"]
    total_debit: MoneyDecimal
    total_credit: MoneyDecimal
    lines: List[OpeningBalanceLineResponse]
    journal_entry_id: Optional[PyObjectId] = None
    approved_by: Optional[str] = None
    posted_at: Optional[datetime] = None
    created_by: Optional[str] = None
    created_at: datetime
