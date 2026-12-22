from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
from typing import List

from app.db.decimal_utils import round_currency
from app.schemas.payment import ManualAllocationInput


@dataclass(frozen=True)
class BillBalances:
    previous_outstanding_principal: Decimal
    accumulated_interest: Decimal          # Full internal precision
    unpaid_current_charges: Decimal


@dataclass(frozen=True)
class AllocationLine:
    bucket: str  # "previous_outstanding_principal" | "accumulated_interest" | "current_charges"
    amount: Decimal


@dataclass(frozen=True)
class AllocationResult:
    lines: List[AllocationLine]
    interest_rounding_residual: Decimal = Decimal("0.00")


class AllocationStrategy(ABC):
    """Strategy interface so future modes (e.g. PRIORITY_BASED) can be added without altering payment_service."""

    mode: str

    @abstractmethod
    def allocate(
        self,
        payment_amount: Decimal,
        balances: BillBalances,
        manual_input: ManualAllocationInput | None = None,
    ) -> AllocationResult:
        raise NotImplementedError


class ManualAllocationStrategy(AllocationStrategy):
    """Option 3: Administrator-controlled manual payment allocation."""

    mode = "MANUAL"

    def allocate(
        self,
        payment_amount: Decimal,
        balances: BillBalances,
        manual_input: ManualAllocationInput | None = None,
    ) -> AllocationResult:
        if manual_input is None:
            raise ValueError("Manual allocation breakdown is required when allocation_mode is MANUAL.")

        p_amt = manual_input.principal_amount
        i_amt = manual_input.interest_amount
        c_amt = manual_input.current_charges_amount

        if p_amt < Decimal("0") or i_amt < Decimal("0") or c_amt < Decimal("0"):
            raise ValueError("Negative allocations are prohibited.")

        total_allocated = p_amt + i_amt + c_amt
        if total_allocated != payment_amount:
            raise ValueError(
                f"Sum of allocations ({total_allocated}) must exactly equal payment amount ({payment_amount})."
            )

        displayed_principal = round_currency(balances.previous_outstanding_principal)
        displayed_interest = round_currency(balances.accumulated_interest)
        displayed_current = round_currency(balances.unpaid_current_charges)

        if p_amt > displayed_principal:
            raise ValueError(
                f"Principal allocation ({p_amt}) exceeds outstanding principal ({displayed_principal})."
            )
        if i_amt > displayed_interest:
            raise ValueError(
                f"Interest allocation ({i_amt}) exceeds accumulated interest ({displayed_interest})."
            )
        if c_amt > displayed_current:
            raise ValueError(
                f"Current charges allocation ({c_amt}) exceeds unpaid current charges ({displayed_current})."
            )

        # Explicit sub-paise residual handling when full displayed interest is settled
        residual = Decimal("0.00")
        if i_amt > Decimal("0") and i_amt == displayed_interest:
            residual = balances.accumulated_interest - i_amt

        lines: List[AllocationLine] = []
        if p_amt > Decimal("0"):
            lines.append(AllocationLine(bucket="previous_outstanding_principal", amount=p_amt))
        if i_amt > Decimal("0"):
            lines.append(AllocationLine(bucket="accumulated_interest", amount=i_amt))
        if c_amt > Decimal("0"):
            lines.append(AllocationLine(bucket="current_charges", amount=c_amt))

        return AllocationResult(lines=lines, interest_rounding_residual=residual)


_STRATEGIES = {
    "MANUAL": ManualAllocationStrategy(),
}


def get_allocation_strategy(mode: str) -> AllocationStrategy:
    strategy = _STRATEGIES.get(mode)
    if strategy is None:
        raise ValueError(f"Unsupported allocation mode: {mode}")
    return strategy
