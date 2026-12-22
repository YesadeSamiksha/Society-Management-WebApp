from decimal import Decimal
import pytest

from app.schemas.payment import ManualAllocationInput
from app.services.allocation_strategy import BillBalances, get_allocation_strategy


def test_manual_allocation_valid():
    strategy = get_allocation_strategy("MANUAL")
    balances = BillBalances(
        previous_outstanding_principal=Decimal("5000.00"),
        accumulated_interest=Decimal("100.00"),
        unpaid_current_charges=Decimal("880.00"),
    )
    alloc = ManualAllocationInput(
        principal_amount=Decimal("2000.00"),
        interest_amount=Decimal("100.00"),
        current_charges_amount=Decimal("400.00"),
    )
    res = strategy.allocate(Decimal("2500.00"), balances, alloc)
    assert len(res.lines) == 3
    assert sum(l.amount for l in res.lines) == Decimal("2500.00")


def test_manual_allocation_rejects_mismatch_sum():
    strategy = get_allocation_strategy("MANUAL")
    balances = BillBalances(Decimal("5000.00"), Decimal("100.00"), Decimal("880.00"))
    alloc = ManualAllocationInput(
        principal_amount=Decimal("1000.00"),
        interest_amount=Decimal("100.00"),
        current_charges_amount=Decimal("0.00"),
    )
    with pytest.raises(ValueError, match="exactly equal"):
        strategy.allocate(Decimal("1500.00"), balances, alloc)


def test_manual_allocation_rejects_exceeding_component_balance():
    strategy = get_allocation_strategy("MANUAL")
    balances = BillBalances(Decimal("5000.00"), Decimal("100.00"), Decimal("880.00"))
    alloc = ManualAllocationInput(
        principal_amount=Decimal("0.00"),
        interest_amount=Decimal("150.00"),
        current_charges_amount=Decimal("0.00"),
    )
    with pytest.raises(ValueError, match="exceeds accumulated interest"):
        strategy.allocate(Decimal("150.00"), balances, alloc)
