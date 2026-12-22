from decimal import Decimal
from app.db.decimal_utils import round_currency

_ONES = [
    "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
    "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
    "Seventeen", "Eighteen", "Nineteen",
]
_TENS = [
    "", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety",
]


def _convert_indian(num: int) -> str:
    if num == 0:
        return ""
    if num >= 1000000000:
        return "Amount Too Large"
    parts = []
    if num >= 10000000:
        parts.append(f"{_convert_indian(num // 10000000)} Crore")
        num %= 10000000
    if num >= 100000:
        parts.append(f"{_convert_indian(num // 100000)} Lakh")
        num %= 100000
    if num >= 1000:
        parts.append(f"{_convert_indian(num // 1000)} Thousand")
        num %= 1000
    if num >= 100:
        parts.append(f"{_ONES[num // 100]} Hundred")
        num %= 100
    if num >= 20:
        ten_str = _TENS[num // 10]
        if num % 10 > 0:
            parts.append(f"{ten_str} {_ONES[num % 10]}")
        else:
            parts.append(ten_str)
    elif num > 0:
        parts.append(_ONES[num])
    return " ".join(p.strip() for p in parts if p.strip())


def amount_in_words(amount: Decimal) -> str:
    """Python port of Module1.AmountInWords from Maintaince_Revise12.xlsm."""
    rounded = round_currency(amount)
    if rounded < Decimal("0.00"):
        return f"Minus {amount_in_words(abs(rounded))}"

    rupees = int(rounded)
    paise = int((rounded - Decimal(rupees)) * 100)

    if rupees == 0:
        result = "Zero Rupees"
    else:
        result = f"{_convert_indian(rupees)} Rupees"

    if paise > 0:
        result = f"{result} and {_convert_indian(paise)} Paise"

    return f"{result} Only"
