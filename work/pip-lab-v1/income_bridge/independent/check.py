"""Reconstruct payment constraints from discounted cash flows. Python 3.12, offline."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import sys
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal as D, getcontext
from fractions import Fraction as Q
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
FUND_DIR = HERE.parents[1] / "teams" / "fund_reality"
SOURCE = FUND_DIR / "Factors.json"
PLAN = HERE.parent / "Plan.md"
ORIGINAL = FUND_DIR / "Plan.md"
LOCKS = {
    SOURCE: "f4782f56663de1f2b6bc0f3362007e4cf1b15057378b569ec662e62b584d8e96",
    PLAN: "3196cd9eb45e244b1c793709625a8b160fb04a8563be2523b3f17cf289e8eaad",
    ORIGINAL: "3e0cd69d729eba2e5956509803e7517eb14fec475b4d48ab33bf0a0af8b2dfd5",
}
getcontext().prec = 72
AMOUNT = 40_000
BILL = 4_000
SCHEDULES = ("save", "spend", "both")
STRESSES = ("original", "poor", "drop_best", "combined")
BANDS = ((0, 0), (1, 1999), (2000, 2000), (2001, 3999), (4000, 4000))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def decimal(q):
    return D(q.numerator) / D(q.denominator)


def fmt(value):
    return "" if value is None else format(value, ".10f")


def write(name, rows):
    with (HERE / name).open("w", encoding="utf-8", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


@dataclass(frozen=True)
class Scenario:
    fund: str
    cost: str
    stress: str
    schedule: str

    def keys(self):
        return vars(self)

    def flows(self, x):
        saved = 0 if self.schedule == "spend" else x
        wages = 0 if self.schedule == "save" else x
        return 12 * saved, 12 * (BILL - wages)


@dataclass(frozen=True)
class Terms:
    saving: tuple
    spending: tuple
    fixed: int
    variable: Q
    removed: int | None
    moved: int | None


def rates(s, source, edge):
    if s.fund == "CASH":
        return Terms((Q(1),) * 15, (Q(1),) * 10, 0, Q(0), None, None)
    data = source[s.fund]
    save = data["annual_2001_2010"] + data["annual_2011_2015"]
    pay = list(data["annual_2016_2025"])
    assert len(save) == 15 and len(pay) == 10
    remove = save.index(max(save)) if s.stress in ("drop_best", "combined") else None
    move = pay.index(min(pay)) if s.stress in ("poor", "combined") else None
    if move is not None:
        pay.insert(0, pay.pop(move))
    charge, drag = ((Q(1, 2000), Q(1)) if s.cost == "base"
                    else (Q(1, 500), Q(199, 200)))

    def apply(v):
        return Q(2 * v + edge, 20_000) * drag

    a = tuple(drag if i == remove else apply(v) for i, v in enumerate(save))
    b = tuple(map(apply, pay))
    assert all(v > 0 for v in a + b) and math.prod(b) > 1
    return Terms(a, b, 1, charge, None if remove is None else 2001 + remove,
                 None if move is None else 2016 + move)


def slopes(s, terms):
    """Piecewise-linear cash flow model. Values before the final fixed sale charge."""
    fee, c = terms.fixed, terms.variable
    conversion = (1 - c) / (1 + c)
    S, G = terms.saving, terms.spending
    # An annual deposit bought in 2001 first receives the 2002 fund return.
    initial = (AMOUNT - fee) * conversion * math.prod(S)
    deposits = conversion * sum(math.prod(S[k:]) for k in range(1, 15))
    # At each reserve, sum what the initial balance and each prior sale would
    # have grown to. No prior modeled balance is used as an input here.
    products = [(math.prod(G[:k], start=Q(1)),
                 sum(math.prod(G[j:k], start=Q(1)) for j in range(1, k + 1)))
                for k in range(10)]

    def margins(x, sample):
        extra, reserve = s.flows(x)
        sample_extra, sample_reserve = s.flows(sample)
        invested = initial + (extra - fee) * deposits if sample_extra else initial
        target = invested + extra
        if sample_extra < sample_reserve:
            start = invested - (reserve - extra) - fee
        elif sample_extra > sample_reserve:
            start = invested + (extra - reserve - fee) * conversion
        else:
            start = invested
        sale = reserve + fee if sample_reserve else 0
        checks = []
        for k, (growth, sales_value) in enumerate(products):
            remaining = start * growth - sale * sales_value
            at_end = remaining * G[k]
            checks.append((f"reserve_{2015+k}", remaining - AMOUNT - fee))
            checks.append((f"year_end_{2016+k}", at_end - AMOUNT - fee))
        checks.append(("restore_2025", at_end - target))
        return checks

    for lo, hi in BANDS:
        # Extend each segment to two arbitrary evaluation points. The order
        # choices stay fixed within the segment, including at no-trade kinks.
        a, b = margins(0, lo), margins(1, lo)
        lines = []
        for (tag, zero), (name, one) in zip(a, b, strict=True):
            assert tag == name
            delta = one - zero
            scale = math.lcm(zero.denominator, delta.denominator)
            lines.append((tag, int(zero * scale), int(delta * scale)))
        yield lo, hi, lines


def solve(s, terms):
    states, bounds = [], []
    for lo, hi, lines in slopes(s, terms):
        bottom, top = lo, hi
        for _, intercept, slope in lines:
            if slope > 0:
                bottom = max(bottom, -(intercept // slope))
            elif slope < 0:
                top = min(top, intercept // (-slope))
            elif intercept < 0:
                top = lo - 1
        if bottom <= top:
            bounds.append((bottom, top))
        for x in range(lo, hi + 1):
            stop = next((tag for tag, a, b in lines if a + b * x < 0), "pass")
            assert (stop == "pass") == (bottom <= x <= top)
            states.append(stop)
    assert len(states) == 4001
    threshold = bounds[0][0] if bounds else None
    if threshold is not None:
        assert states.count("pass") == 4001 - threshold
    return threshold, states


def witness(s, terms, x):
    """Second method, forward exposure with explicit purchase and sale budgets."""
    fee, c = D(terms.fixed), decimal(terms.variable)
    annual = D(12 * x if s.schedule in ("save", "both") else 0)
    direct = D(x if s.schedule in ("spend", "both") else 0)
    need = 12 * (BILL - direct)
    exposure = (AMOUNT - fee) / (1 + c)
    for year, factor in enumerate(terms.saving, 2001):
        exposure *= decimal(factor)
        if year < 2015 and annual:
            exposure += (annual - fee) / (1 + c)
    start = exposure * (1 - c) - fee + annual
    earmarked = sold = from_savings = D(0)
    min_mark, min_label = start, "opening_2015"
    stop = "pass"
    took = 0
    refused_gap = None
    for i, factor in enumerate(terms.spending):
        cash = annual if i == 0 else D(0)
        delta = need - cash
        proposed = exposure
        if delta > 0:
            proposed -= (delta + fee) / (1 - c)
        elif delta < 0:
            proposed += (-delta - fee) / (1 + c)
        mark = proposed * (1 - c) - fee
        if mark < AMOUNT:
            stop = f"reserve_{2015+i}"
            refused_gap = AMOUNT - mark
            break
        exposure = proposed
        if mark < min_mark:
            min_mark, min_label = mark, f"reserve_{2015+i}"
        earmarked += need
        sold += max(delta, 0)
        from_savings += min(need, cash)
        took += 12
        exposure *= decimal(factor)
        mark = exposure * (1 - c) - fee
        if mark < min_mark:
            min_mark, min_label = mark, f"year_end_{2016+i}"
        if mark < AMOUNT:
            stop = f"year_end_{2016+i}"
            break
    if stop == "pass" and mark < start:
        stop = "restore_2025"
    ok = stop == "pass"
    assert earmarked == sold + from_savings
    assert direct * took + earmarked == BILL * took
    # The zero-rate cash account has no sales. All its withdrawals come from cash.
    if s.fund == "CASH":
        sold, from_savings = D(0), earmarked
    if ok:
        assert took == 120 and min_mark >= AMOUNT and mark >= start
    return {
        "amount": x, "stop": stop, "pre_spend": fmt(start), "saved_earnings": int(15 * annual),
        "supplied_principal": int(AMOUNT + 15 * annual),
        "direct_per_month": int(direct), "portfolio_per_month": int(BILL - direct),
        "months_reserved": took, "direct_for_reserved_months": int(direct * took),
        "portfolio_reserved": int(earmarked), "cash_used": int(from_savings),
        "net_fund_sales": int(sold), "worst_mark_at": min_label,
        "worst_mark": fmt(None if not ok and min_label == "year_end_2025" else min_mark),
        "rejected_reserve_gap": fmt(refused_gap), "ending": fmt(mark if ok else None),
        "ending_change": fmt(mark - start if ok else None),
        "spending_gain": fmt(mark + earmarked - start if ok else None),
    }


def main():
    assert sys.version_info[:2] == (3, 12) and __debug__
    for p, expected in LOCKS.items():
        assert sha(p) == expected, p.name
    source = json.loads(SOURCE.read_bytes())
    scenarios = [Scenario(*combo) for combo in product(
        ("IJS", "IJR"), ("base", "higher"), STRESSES, SCHEDULES)]
    scenarios += [Scenario("CASH", "none", "original", mode) for mode in SCHEDULES]
    cases, details, stops = [], [], []
    checked_paths = 0
    for s in scenarios:
        edges = (0,) if s.fund == "CASH" else (0, -1, 1)
        solutions = {}
        for edge in edges:
            t = rates(s, source, edge)
            minimum, statuses = solve(s, t)
            checked_paths += len(statuses)
            solutions[edge] = (minimum, statuses)
            for stop, n in Counter(statuses).items():
                stops.append({**s.keys(), "edge": edge, "stop": stop, "count": n})
            probes = {0, 900, 1000, 1999, 2000, 2001, 3999, 4000}
            if minimum is not None:
                probes.update({minimum, max(0, minimum - 1), (minimum * 9) // 10})
            for x in sorted(probes):
                test = witness(s, t, x)
                assert test["stop"] == statuses[x], (s, edge, x, test["stop"], statuses[x])
                details.append({**s.keys(), "edge": edge, **test})
        minimum, status = solutions[0]
        lower = solutions.get(-1, solutions[0])[0]
        higher = solutions.get(1, solutions[0])[0]
        if minimum is not None:
            assert higher <= minimum <= lower
        reduced = minimum * 9 // 10 if minimum is not None else None
        cases.append({
            **s.keys(), "threshold": minimum, "low_threshold": lower, "high_threshold": higher,
            "passes_1000": int(status[1000] == "pass"), "reduced_amount": reduced,
            "passes_reduced": int(status[reduced] == "pass") if reduced is not None else None,
            "stop_1000": status[1000], "stop_900": status[900],
            "stop_reduced": status[reduced] if reduced is not None else None,
            "stop_below": status[minimum - 1] if minimum else None,
            "margin_1000": 1000 - minimum if minimum is not None else None,
            "passes_in_range": status.count("pass"), "removed_year": t.removed, "moved_year": t.moved,
        })
        assert status[0] != "pass"
    assert len(cases) == 51 and checked_paths == 147 * 4001
    assert [r["threshold"] for r in cases if r["fund"] == "CASH"] == [None, 4000, 4000]
    write("Cases.csv", cases)
    write("Details.csv", details)
    write("Stops.csv", stops)
    receipt = {
        "study": "PIP-306", "date_utc": "2026-12-29", "python": sys.version.split()[0],
        "inputs": {p.relative_to(HERE.parents[1]).as_posix(): v for p, v in LOCKS.items()},
        "sha256": {name: sha(HERE / name) for name in
                   ("Protocol.md", "check.py", "Cases.csv", "Details.csv", "Stops.csv")},
        "fund_cases": 48, "idle_cash_cases": 3, "integer_amounts_evaluated": checked_paths,
        "decimal_witnesses_checked": len(details),
        "edge": {"-1": "all lower factors", "0": "printed", "1": "all higher factors"},
        "notes": "Worst year moved first. Removed saving factor stays 1 before cost at each edge.",
    }
    (HERE / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
