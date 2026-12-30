"""A separate rolling record for each account, updated only by funded purchases."""
from decimal import Decimal

WEEK_SECONDS = 168 * 3600
LIMIT = Decimal("0.62")
MIN_PRINCIPAL = Decimal("0.42")


class Rolling:
    def __init__(self):
        self.last = {}

    def remaining(self, symbol, entry):
        assert isinstance(symbol, str) and symbol and isinstance(entry, int)
        if symbol in self.last:
            when, debit = self.last[symbol]
            assert entry >= when, "entries must be chronological"
            if entry - when < WEEK_SECONDS:
                return LIMIT - debit
        return LIMIT

    def allows(self, symbol, entry):
        return self.remaining(symbol, entry) >= MIN_PRINCIPAL

    def funded(self, symbol, entry, debit):
        assert isinstance(debit, Decimal) and debit.is_finite()
        assert MIN_PRINCIPAL < debit <= self.remaining(symbol, entry)
        self.last[symbol] = (entry, debit)


def precheck(rolling, decision, symbol, busy, end):
    if not symbol:
        return "blank"
    if decision <= busy:
        return "busy"
    if decision + 25 * 3600 >= end:
        return "late"
    if rolling is not None and not rolling.allows(symbol, decision + 3600):
        return "budget"
    return "quote"
