"""Exact costs on a retained subset of one PIP-388 ledger, with no repricing."""
from decimal import Decimal, InvalidOperation
from fractions import Fraction


def _number(row, name):
    text = row.get(name)
    if type(text) is not str or not text.strip():
        raise ValueError("missing " + name)
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("malformed " + name) from exc
    if not value.is_finite():
        raise ValueError("nonfinite " + name)
    return Fraction(value)


def amounts(sales):
    """Return dollar fractions and a count of exact 50-cent pre-fee purchases.

    Exclusions are already fixed by the caller. The original running balance
    may include omitted rows, so only the individual debits and credits enter.
    """
    sums = {k: Fraction(0) for k in ("principal", "gross", "fees", "drag", "net", "expense")}
    at_50 = 0
    case = None
    for row in sales:
        micro, q, buy, sell, debit, credit, net, gross = (
            _number(row, k) for k in "micro units buy sell debit credit net gross".split()
        )
        identity = (row.get("window"), row.get("feed"), micro)
        if case is None:
            case = identity
        if case != identity or micro not in (0, 200) or min(q, buy, sell) <= 0:
            raise ValueError("mixed ledger or invalid price, size or charge")
        principal, sale = q * buy, q * sell
        fixed = micro / 1000000
        entry_cost = principal / 1000 + fixed
        exit_cost = sale / 1000 + fixed
        if debit != principal + entry_cost or credit != sale - exit_cost:
            raise ValueError("incorrect leg cost")
        if net != credit - debit:
            raise ValueError("net does not match settlement")
        fees = entry_cost + exit_cost
        drag = gross - (sale - principal)
        if drag < 0 or fees + drag != gross - net:
            raise ValueError("unreconciled price and tick adjustments")
        at_50 += principal == Fraction(1, 2)
        sums["principal"] += principal
        sums["gross"] += gross
        sums["fees"] += fees
        sums["drag"] += drag
        sums["net"] += net
        sums["expense"] += gross - net
    assert sums["expense"] == sums["fees"] + sums["drag"] == sums["gross"] - sums["net"]
    return dict(sums, at_50=at_50)


def tests() -> int:
    a = dict(window="all", feed="synthetic", micro="200", units=".25", buy="2.00",
             sell="2.20", debit=".5007", credit=".54925", net=".04855", gross=".052")
    b = dict(a, buy="2.20", sell="2.00", debit=".55075", credit=".4993",
             net="-.05145", gross="-.048")
    whole = amounts([a, b])
    assert whole["principal"] == Fraction(105, 100) and whole["at_50"] == 1
    assert whole["fees"] == Fraction(29, 10000) and whole["drag"] == Fraction(4, 1000)
    assert whole["gross"] == Fraction(4, 1000) and whole["net"] == Fraction(-29, 10000)
    assert whole["expense"] == Fraction(69, 10000)
    retained, removed = amounts([b]), amounts([a])
    assert retained["at_50"] == 0 and retained["net"] == Fraction(-5145, 100000)
    assert all(retained[k] + removed[k] == whole[k] for k in whole)
    assert all(type(v) is (int if k == "at_50" else Fraction) for k, v in whole.items())
    assert all(v == 0 for v in amounts([]).values())
    zero = amounts([dict(a, micro="0", debit=".5005", credit=".54945", net=".04895")])
    assert zero["fees"] == Fraction(105, 100000) and zero["at_50"] == 1
    assert removed["expense"] - zero["expense"] == Fraction(4, 10000)
    near = dict(a, buy="2.000004", debit=".500701001", net=".048548999")
    assert amounts([near])["at_50"] == 0
    bad = [
        [dict(a, gross=None)], [dict(a, gross=".049")], [dict(a, credit="NaN")],
        [dict(a, debit=".5009", net=".04835")], [dict(a, credit=".54905", net=".04835")],
        [dict(a, debit=".5006", credit=".54915")], [dict(a, net=".04854")],
        [a, dict(b, window="other")], [a, dict(b, feed="other")],
        [a, dict(b, micro="0", debit=".55055", credit=".4995", net="-.05105")],
    ]
    for malformed in bad:
        try:
            amounts(malformed)
        except ValueError:
            continue
        raise AssertionError("accepted invalid or mixed ledger")
    return 11 + len(bad)
