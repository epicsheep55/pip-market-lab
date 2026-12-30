"""Independent listed property checks. Only the frozen fictional terms apply."""
from fractions import Fraction as F


# 10^-8 ILS units keep the discount and a sale fee exact even after a 5-agorot drop.
U = 100_000_000
BUY = 2_002_000_000
FX_IN = 348_250_000


def _capacity(usd):
    left, right = 0, usd + 1
    while right - left > 1:
        middle = (left + right) // 2
        if middle * BUY <= usd * FX_IN:
            left = middle
        else:
            right = middle
    return left if left >= 22 else 0


def _expected(usd, mode):
    n = _capacity(usd)
    assert n >= 22 and n * BUY <= usd * FX_IN < (n + 1) * BUY
    spare = usd * FX_IN - n * BUY
    values = [F(usd)]
    for m in range(13):
        quarters = m // 3
        income = (15_000_000 * quarters if mode in ("base", "stress") else 0)
        total = 0 if mode == "withheld" else quarters * 20_000_000
        capital = total - income
        shock = mode == "stress" and m >= 7
        nav = (18 if shock else 20) * U - capital
        price = nav * 95 // 100 if shock else nav
        assert price % 1000 == 0
        liquidation = spare + n * (price - price // 1000)
        rate = F(199, 770 if shock else 700)
        values.append(F(liquidation + n * total, U) * rate)
    # Exhaustive comparison of all time-ordered pairs, including dollar cash.
    dd = max(1 - values[j] / values[i] for i in range(14) for j in range(i, 14))
    expected = dict(
        opening_ils=F(usd * FX_IN, U), receipt_ils=F(total * n, U),
        income_ils=F(income * n, U), returned_capital_ils=F(capital * n, U),
        ending_usd=values[-1], spent_ending_usd=F(liquidation, U) * rate,
        gain_usd=values[-1] - usd, drawdown=dd,
        final_nav_ils=F(nav, U), final_price_ils=F(price, U),
    )
    return expected, rate, F(spare, U), values


def _check_one(listed, usd, mode, sale):
    row = listed(usd, mode, sale)
    n = _capacity(usd)
    case = usd, mode, sale
    assert type(row["shares"]) is int and row["shares"] == n, case
    if n == 0:
        assert row["status"] == "idle", case
        assert row["ending_usd"] == usd and row["gain_usd"] == 0, case
        for name in ("receipt_ils", "income_ils", "returned_capital_ils"):
            assert row[name] == 0, (case, name)
        return
    if not sale:
        assert row["status"] == "open", case
        for name in ("ending_usd", "gain_usd", "drawdown", "spent_ending_usd"):
            assert row[name] is None, (case, name)
        return
    assert row["status"] == "modeled", case
    want, rate, spare, _ = _expected(usd, mode)
    for name, expected in want.items():
        assert type(row[name]) is F and row[name] == expected, (case, name, row[name], expected)
    be = row["breakeven_price_ils"]
    assert type(be) is F and be > 0, case
    # Test the supplied root by substituting it into the local cash ledger.
    for offset in (-1, 0, 1):
        px = be + F(offset, U)
        value = rate * (spare + row["receipt_ils"] + n * px * F(999, 1000))
        assert (value > usd) - (value < usd) == offset, (case, "break-even", offset)
    assert (row["final_price_ils"] > be) == (row["gain_usd"] > 0), case
    assert row["receipt_ils"] == row["income_ils"] + row["returned_capital_ils"], case
    assert row["ending_usd"] - row["spent_ending_usd"] == row["receipt_ils"] * rate, case


def check(listed):
    """Count budget/scenario/exit cases once each, not individual assertions."""
    first = next(usd for usd in range(1, 1000) if _capacity(usd))
    step = next(usd for usd in range(first, 1000) if _capacity(usd) == 23)
    assert (first, step) == (127, 133)
    assert 22 * BUY > (first - 1) * FX_IN and 22 * BUY <= first * FX_IN
    cases = 0
    for mode in ("base", "capital", "withheld", "stress"):
        for usd in (8, first - 1, first, step - 1, step, 40_000):
            _check_one(listed, usd, mode, True)
            cases += 1
        for usd in (first, 40_000):
            _check_one(listed, usd, mode, False)
            cases += 1
    return cases
