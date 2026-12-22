from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.db.decimal_utils import round_currency

ANNUAL_RATE = Decimal("0.12")
DAY_COUNT_BASIS = Decimal("360")
GRACE_PERIOD_DAYS = 30


@dataclass(frozen=True)
class DistributionSchedule:
    distribution_date: date
    due_date: date
    interest_accrual_start_date: date


@dataclass(frozen=True)
class InterestAccrualResult:
    period_start_date: date
    period_end_date: date
    eligible_overdue_days: int
    principal_snapshot: Decimal
    raw_interest: Decimal
    rounded_interest: Decimal


@dataclass(frozen=True)
class BackdatedReconciliationResult:
    period_start_date: date
    period_end_date: date
    affected_days: int
    old_principal: Decimal
    new_principal: Decimal
    reversal_amount: Decimal       # Negative: reverses excess/old interest for affected period
    recalculated_amount: Decimal   # Non-negative: simple interest on new_principal for affected period
    net_adjustment: Decimal        # reversal_amount + recalculated_amount


def compute_distribution_schedule(
    distribution_date: date,
    grace_period_days: int = GRACE_PERIOD_DAYS,
) -> DistributionSchedule:
    """
    Distribution date is day 0.
    Due date = distribution_date + 30 calendar days.
    Interest accrual starts on due_date + 1 day.
    """
    due_date = distribution_date + timedelta(days=grace_period_days)
    accrual_start = due_date + timedelta(days=1)
    return DistributionSchedule(
        distribution_date=distribution_date,
        due_date=due_date,
        interest_accrual_start_date=accrual_start,
    )


def calculate_daily_simple_interest(
    outstanding_principal: Decimal,
    interest_accrual_start_date: date | None,
    last_accrued_through_date: date | None,
    as_of_date: date,
    annual_rate: Decimal = ANNUAL_RATE,
    day_count_basis: Decimal = DAY_COUNT_BASIS,
) -> InterestAccrualResult | None:
    """
    Calculate daily simple interest on previous outstanding principal only.
    - Never calculates interest before interest_accrual_start_date.
    - Never compounds accumulated interest.
    - Maintains high internal Decimal precision; provides ROUND_HALF_UP 2dp display total.
    """
    if interest_accrual_start_date is None or outstanding_principal <= Decimal("0"):
        return None

    period_start = (
        max(interest_accrual_start_date, last_accrued_through_date + timedelta(days=1))
        if last_accrued_through_date is not None
        else interest_accrual_start_date
    )

    if as_of_date < period_start:
        return None

    eligible_days = (as_of_date - period_start).days + 1
    raw_interest = (
        outstanding_principal * annual_rate * Decimal(eligible_days)
    ) / day_count_basis

    return InterestAccrualResult(
        period_start_date=period_start,
        period_end_date=as_of_date,
        eligible_overdue_days=eligible_days,
        principal_snapshot=outstanding_principal,
        raw_interest=raw_interest,
        rounded_interest=round_currency(raw_interest),
    )


def calculate_backdated_reconciliation(
    old_principal: Decimal,
    new_principal: Decimal,
    interest_accrual_start_date: date | None,
    last_accrued_through_date: date | None,
    effective_payment_date: date,
    annual_rate: Decimal = ANNUAL_RATE,
    day_count_basis: Decimal = DAY_COUNT_BASIS,
) -> BackdatedReconciliationResult | None:
    """
    Reconcile excess interest when a backdated payment reduces principal on effective_payment_date
    after interest has already been posted through last_accrued_through_date >= effective_payment_date.
    """
    if (
        interest_accrual_start_date is None
        or last_accrued_through_date is None
        or old_principal == new_principal
        or effective_payment_date > last_accrued_through_date
    ):
        return None

    reconcile_start = max(interest_accrual_start_date, effective_payment_date)
    if reconcile_start > last_accrued_through_date:
        return None

    affected_days = (last_accrued_through_date - reconcile_start).days + 1
    old_interest = (old_principal * annual_rate * Decimal(affected_days)) / day_count_basis
    new_interest = (new_principal * annual_rate * Decimal(affected_days)) / day_count_basis
    reversal_amount = -old_interest
    net_adjustment = reversal_amount + new_interest

    return BackdatedReconciliationResult(
        period_start_date=reconcile_start,
        period_end_date=last_accrued_through_date,
        affected_days=affected_days,
        old_principal=old_principal,
        new_principal=new_principal,
        reversal_amount=reversal_amount,
        recalculated_amount=new_interest,
        net_adjustment=net_adjustment,
    )
