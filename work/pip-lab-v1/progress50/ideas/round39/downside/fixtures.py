"""Invented single-unit orders. Amounts and comparisons use exact dollars."""
from fractions import Fraction as F


SYMBOLS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
PICK = SYMBOLS[0]
UNIT = F(999, 100000)


def amount(steps, micro=0):
    # Buy open 0.4990, sell open 0.5011 plus steps of 0.0100. Tick 0.0001.
    buy_ticks = (4990 * 1001 + 999) // 1000
    sell_ticks = (5011 + 100 * steps) * 999 // 1000
    debit = F(buy_ticks * 1001, 10_000_000) + F(micro, 1_000_000)
    credit = F(sell_ticks * 999, 10_000_000) - F(micro, 1_000_000)
    assert buy_ticks == 4995 and F("0.42") <= debit <= F("0.62")
    return credit - debit


def offers(steps, micro=0):
    # Strings are explicit refusals or missing evidence, never monetary zero.
    return dict(zip(SYMBOLS, (amount(k, micro) if type(k) is int else k
                              for k in steps), strict=True))


def fixtures(micro=0):
    first = offers([1, 0, 0, 0, 0, 0, 0], micro)
    second = offers([1, 3, "close", "open", "close", "open", "close"], micro)
    return first, second


def match(symbol, row):
    if symbol == "":
        return "blank", None
    if set(row) != set(SYMBOLS) or "missing" in row.values():
        return "missing", None
    if row[symbol] in ("open", "close"):
        return "refused", None
    peers = [x for s, x in row.items() if s != symbol and isinstance(x, F)]
    if not peers:
        return "alone", None
    assert isinstance(row[symbol], F)
    return "matched", row[symbol] - sum(peers) / len(peers)


def demonstration():
    for micro in (0, 200):
        first, second = fixtures(micro)
        a, b = (match(PICK, group)[1] for group in (first, second))
        assert (a, b) == (UNIT, -2 * UNIT)
        equal = (a + b) / 2
        pooled = (6*a + b) / 7
        assert equal == -UNIT/2 and pooled == 4*UNIT/7
        assert second[PICK] - second[SYMBOLS[1]] / 6 > 0
        print(f"{micro} microdollars per side: equal review {equal}, pooled {pooled} dollars")
    first, second = fixtures()
    assert second[PICK] - second[SYMBOLS[1]] / 6 == UNIT / 2
    assert match("", {}) == ("blank", None)
    assert match(PICK, {s: x for s, x in first.items() if s != PICK}) == ("missing", None)
    assert match(PICK, first | {PICK: "missing"}) == ("missing", None)
    assert match(PICK, first | {SYMBOLS[-1]: "missing"}) == ("missing", None)
    assert match(PICK, first | {PICK: "open"}) == ("refused", None)
    assert match(PICK, first | {PICK: "close"}) == ("refused", None)
    assert match(PICK, offers([1] + ["open"]*6)) == ("alone", None)
    assert match(PICK, offers([1, 0] + ["close"]*5)) == ("matched", UNIT)
    assert match(PICK, offers([0]*7)) == ("matched", 0)
    print("9 eligibility checks passed")


if __name__ == "__main__":
    demonstration()
