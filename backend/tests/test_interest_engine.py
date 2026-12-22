from datetime import date
from decimal import Decimal

from app.services.interest_engine import (
    calculate_daily_simple_interest,
    compute_distribution_schedule,
)


def test_distribution_schedule_30_days():
    sched = compute_distribution_schedule(date(2026, 7, 15))
    assert sched.distribution_date == date(2026, 7, 15)
    assert sched.due_date == date(2026, 8, 14)
    assert sched.interest_accrual_start_date == date(2026, 8, 15)


def test_no_interest_on_undistributed_or_before_start_date():
    assert calculate_daily_simple_interest(Decimal("10000"), None, None, date(2026, 9, 1)) is None
    assert calculate_daily_simple_interest(Decimal("10000"), date(2026, 8, 15), None, date(2026, 8, 14)) is None


def test_30_day_overdue_interest_10000_produces_100():
    res = calculate_daily_simple_interest(
        outstanding_principal=Decimal("10000.00"),
        interest_accrual_start_date=date(2026, 8, 15),
        last_accrued_through_date=None,
        as_of_date=date(2026, 9, 13),  # 17 days in Aug + 13 days in Sep = 30 days
    )
    assert res is not None
    assert res.eligible_overdue_days == 30
    assert res.rounded_interest == Decimal("100.00")


def test_partial_payment_segmentation_no_compounding():
    # Window 1: 15 Aug - 24 Aug (10 days) on 10,000
    w1 = calculate_daily_simple_interest(
        outstanding_principal=Decimal("10000.00"),
        interest_accrual_start_date=date(2026, 8, 15),
        last_accrued_through_date=None,
        as_of_date=date(2026, 8, 24),
    )
    assert w1 is not None
    assert w1.eligible_overdue_days == 10
    assert w1.rounded_interest == Decimal("33.33")

    # Window 2: 25 Aug - 13 Sep (20 days) on reduced 6,000 principal
    w2 = calculate_daily_simple_interest(
        outstanding_principal=Decimal("6000.00"),
        interest_accrual_start_date=date(2026, 8, 15),
        last_accrued_through_date=date(2026, 8, 24),
        as_of_date=date(2026, 9, 13),
    )
    assert w2 is not None
    assert w2.period_start_date == date(2026, 8, 25)
    assert w2.eligible_overdue_days == 20
    assert w2.rounded_interest == Decimal("40.00")
