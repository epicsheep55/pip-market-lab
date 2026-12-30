"""PIP-397 independent audit from prior realized sales, with no market reads."""
import csv
from fractions import Fraction as F
from itertools import product
from pathlib import Path
from typing import NamedTuple


SOURCE = "ideas/round47/critic/Sales.csv"
BASES = tuple(product(("full", "restart"), ("kucoin", "binance"), (0, 200)))
SCOPES = ("whole", "sale", "coin", "month")
CENT_CAP = F(62, 100)
MICRO = F(1, 1_000_000)


class Trade(NamedTuple):
    sale: str
    coin: str
    month: str
    principal: F
    gross: F
    debit: F
    credit: F
    fees: F

    @property
    def net(self):
        return self.credit - self.debit


def _ledger(raw, micro):
    book, prior, settled = [], "", F(8)
    fixed = micro * MICRO
    for t in raw:
        assert t["symbol"] and prior < t["entry"] <= t["exit"], "inconsistent exit order"
        prior = t["exit"]
        q, buy, sell, debit, credit, net, gross, after = (
            F(t[k]) for k in "units buy sell debit credit net gross settled".split())
        principal, proceeds = q * buy, q * sell
        assert min(q, buy, sell) > 0 and principal >= F(42, 100)
        assert 1000 * (debit - fixed) == 1001 * principal
        assert 1000 * (credit + fixed) == 999 * proceeds
        assert debit <= min(CENT_CAP, settled / 10)
        assert credit - debit == net and after == settled + net
        charges = (principal + proceeds) / 1000 + 2 * fixed
        assert gross >= net + charges
        book.append(Trade(prior, t["symbol"], prior[:7], principal, gross, debit, credit, charges))
        settled = after
    return book


def _select(book, scope):
    if scope == "whole":
        return "", book
    profits = {}
    for t in book:
        name = getattr(t, scope)
        profits[name] = profits.get(name, F(0)) + t.net
    positive = [(-amount, name) for name, amount in profits.items() if amount > 0]
    if not positive:
        return "", book
    winner = min(positive)[1]
    return winner, [t for t in book if getattr(t, scope) != winner]


def _cash(book, charge):
    """Test the proposed cost directly, regardless of its algebraic derivation."""
    balance = F(8)
    gaps = []
    for t in book:
        spend = t.debit + charge
        gaps.append(balance - 10 * spend)
        balance -= spend
        balance += t.credit - charge
    return min(gaps), balance


def _verify(book, row):
    omitted, keep = _select(book, row["scope"])
    n = len(keep)
    assert row["omitted"] == omitted and type(row["sales"]) is int and row["sales"] == n
    net = sum((t.net for t in keep), F(0))
    gross = sum((t.gross for t in keep), F(0))
    fees = sum((t.fees for t in keep), F(0))
    slack = sorted(CENT_CAP - t.debit for t in keep)

    def expect(field, expected):
        got = row[field]
        assert type(got) is type(expected) and got == expected, (field, expected, got)

    expect("principal", sum((t.principal for t in keep), F(0)))
    expect("gross", gross)
    expect("fees", fees)
    expect("drag", gross - net - fees)
    expect("net", net)
    expect("expense", gross - net)
    expect("total_slack", sum(slack, F(0)))
    expect("below_one", sum(v < MICRO for v in slack))
    expect("below_200", sum(v < 200 * MICRO for v in slack))
    if not n:
        for key in ("signed", "allowance", "minimum", "median", "maximum",
                    "cash_limit", "strict_micro", "joint_micro"):
            expect(key, None)
        return

    expect("minimum", slack[0])
    expect("median", (slack[(n-1)//2] + slack[n//2]) / 2)
    expect("maximum", slack[-1])
    signed = row["signed"]
    assert type(signed) is F and _cash(keep, signed)[1] == 8, "break-even equality"
    expect("allowance", signed if net >= 0 else None)
    limit = row["cash_limit"]
    assert type(limit) is F and _cash(keep, limit)[0] == 0, "10% constraint never binds exactly"
    assert _cash(keep, limit + MICRO)[0] < 0

    def viable(k, both):
        fee = k * MICRO
        room, ending = _cash(keep, fee)
        return ending > 8 and (not both or (room >= 0 and slack[0] >= fee))

    for field, both in (("strict_micro", False), ("joint_micro", True)):
        k = row[field]
        if k is None:
            assert not viable(0, both), (field, "zero already feasible")
        else:
            assert type(k) is int and k >= 0 and viable(k, both), (field, "too high")
            assert not viable(k + 1, both), (field, "next millionth still works")


def check(p: Path, rows: list[dict]) -> int:
    raw = {base: [] for base in BASES}
    with (p / SOURCE).open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        assert len(reader.fieldnames) == len(set(reader.fieldnames))
        for t in reader:
            base = t["window"], t["feed"], int(t["micro"])
            assert base in raw and None not in t
            raw[base].append(t)
    books = {base: _ledger(sales, base[2]) for base, sales in raw.items()}
    assert all(books.values()), "missing original sales"
    seen = set()
    for row in rows:
        base = row["window"], row["feed"], row["micro"]
        key = base, row["scope"]
        assert type(base[2]) is int and row["scope"] in SCOPES and key not in seen and base in books
        _verify(books[base], row)
        seen.add(key)
    assert seen == set(product(BASES, SCOPES)), "incomplete comparison"
    return len(seen)


def tests():
    """Invented examples. The earning limit and the feasible limit can disagree."""
    t = dict(symbol="Y", entry="2025-01-01T01:00Z", exit="2025-01-02T01:00Z",
             units="1", buy=".5", sell=".52", debit=".5005", credit=".51948",
             net=".01898", gross=".023", settled="8.01898")
    single = _ledger([t], 0)
    first = dict(scope="whole", omitted="", sales=1, principal=F(".5"), gross=F(".023"),
                 fees=F(".00102"), drag=F(".003"), net=F(".01898"), expense=F(".00402"),
                 signed=F(".00949"), allowance=F(".00949"), total_slack=F(".1195"),
                 minimum=F(".1195"), median=F(".1195"), maximum=F(".1195"),
                 cash_limit=F(".2995"), strict_micro=9489, below_one=0, below_200=0,
                 joint_micro=9489)
    _verify(single, first)
    empty = dict(first, scope="sale", omitted=t["exit"], sales=0)
    empty.update(dict.fromkeys("principal gross fees drag net expense total_slack".split(), F(0)))
    empty.update(dict.fromkeys("signed allowance minimum median maximum cash_limit strict_micro joint_micro".split()))
    _verify(single, empty)

    # Two abstract paid receipts lie exactly at one and 200 millionths of slack.
    # The second 10% test binds with two previous fees, so 12x = 8.02 - 6.198.
    pair = [Trade("2025-01-02", "Y", "2025-01", F(".619"), F(".023"),
                  F(".619999"), F(".639999"), F(".002")),
            Trade("2025-02-02", "A", "2025-02", F(".619"), F(".023"),
                  F(".6198"), F(".6398"), F(".002"))]
    joint = dict(first, sales=2, principal=F("1.238"), gross=F(".046"), fees=F(".004"),
                 drag=F(".002"), net=F(".04"), expense=F(".006"), signed=F(".01"),
                 allowance=F(".01"), total_slack=201*MICRO, minimum=MICRO,
                 median=201*MICRO/2, maximum=200*MICRO, cash_limit=F("1.822")/12,
                 strict_micro=9999, below_one=0, below_200=1, joint_micro=1)
    _verify(pair, joint)
    assert _select(pair, "sale")[0] == "2025-01-02"
    assert _select(pair, "coin")[0] == "A"
    assert _select(pair, "month")[0] == "2025-01"
    for delta in (0, -1):
        receipt = [single[0]._replace(credit=F(".5005") + delta*MICRO)]
        no_win = dict(first, scope="month", gross=F(".023"), net=delta*MICRO,
                      drag=F(".02198") - delta*MICRO, expense=F(".023") - delta*MICRO,
                      signed=delta*MICRO/2, allowance=None if delta else F(0),
                      strict_micro=None, joint_micro=None)
        _verify(receipt, no_win)
    wrong = [dict(strict_micro=10_000), dict(joint_micro=9999), dict(joint_micro=2),
             dict(joint_micro=0), dict(cash_limit=F("1.822")/10),
             dict(below_one=1), dict(below_200=2), dict(signed=F("-.01")),
             dict(median=MICRO), dict(allowance=F(".009999")), dict(total_slack=200*MICRO),
             dict(omitted="Y"), dict(net=F("-.04"))]
    for patch in wrong:
        try:
            _verify(pair, joint | patch)
        except AssertionError:
            continue
        raise AssertionError(("unnoticed mutation", patch))
    return 8 + len(wrong)
