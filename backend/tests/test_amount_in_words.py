from decimal import Decimal
from app.utils.amount_in_words import amount_in_words


def test_amount_in_words_indian_format():
    assert amount_in_words(Decimal("880.00")) == "Eight Hundred Eighty Rupees Only"
    assert amount_in_words(Decimal("0.00")) == "Zero Rupees Only"
    assert amount_in_words(Decimal("125000.50")) == "One Lakh Twenty Five Thousand Rupees and Fifty Paise Only"
