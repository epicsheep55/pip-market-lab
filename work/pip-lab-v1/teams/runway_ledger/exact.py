"""Independent PIP-283 arithmetic. Read the private source locally, never save rates."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction as Q
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
PLAN = HERE.parents[1] / "runways/Plan.md"
SOURCE_RECORD = HERE.parent / "long_market/Source.json"
SOURCE = HERE.parent / "long_market/private/histret.html"
EXPECTED = {
    PLAN: "d6150810d745f6ef051dfd33a49484daf251df6eb40c46391455b877dc431727",
    SOURCE_RECORD: "c89d435b8b8e0be23a9a220ea11af06a961203875e510e48ef6062ebd9457034",
    SOURCE: "502ce80f847e9aeb1a8cff859d4baa3adcd7fe724490d724272fd332e8d8513d",
}
DATES = tuple(range(1928, 2024))
PLANS = ("Equity", "Balanced", "NoEquity", "Reserve", "Cash")
COSTS = ("Base", "Stress")
PATHS = ("observed", "replace")
TERMS = (5, 10, 15, 20, 30)
RETIREMENTS = (10, 20)
SAVINGS = (0, 500, 1000, 2000)
KEY = ("strategy", "cost", "path", "years", "spend", "saving", "start")
TESTS = ("exhaustion", "contributions", "both")
FIELDS = (*KEY, "removed", "principal", "capital", *TESTS)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verified_source():
    for f, digest in EXPECTED.items():
        require(sha256(f.read_bytes()).hexdigest() == digest, f"Hash mismatch for {f.name}")
    source = SOURCE.read_bytes()
    record = json.loads(SOURCE_RECORD.read_text(encoding="utf8"))
    require(record["sha256"] == EXPECTED[SOURCE] and record["bytes"] == len(source),
            "Wrong source version or length")
    return parse(source.decode("mac_roman"))


def parse(text):
    # This vintage has a single, flat Excel-export table, with explicit cell ends.
    table = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr\s*>", text, re.I | re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td\s*>", row, re.I | re.S)
        table.append(tuple(" ".join(unescape(re.sub("<[^>]*>", "", v)).split())
                           for v in cells))
    require(len(table) == len(DATES) + 3, "Changed number of table rows")
    require(table[0][-1:] == ("Annual Real Returns",), "Missing grouped real header")
    require(len(table[1]) == 24 and table[1][0] == "Year" and table[1][1:5] == (
        "S&P 500 (includes dividends)", "3-month T.Bill",
        "US T. Bond (10-year)", "Baa Corporate Bond"), "Wrong nominal columns")
    # The unusual bond heading is printed this way in the frozen vintage.
    require(table[1][17:22] == ("Inflation Rate", "S&P 500 (includes dividends)2",
            "3-month T. Bill (Real)", "!0-year T.Bonds", "Baa Corp Bonds"),
            "Wrong real or inflation columns")
    require(not table[-1] or not re.fullmatch(r"\d{4}", table[-1][0]), "Extra year")
    return {year: unpack(row, year) for year, row in zip(DATES, table[2:-1], strict=True)}


def gross(token):
    require(re.fullmatch(r"-?[0-9]+\.[0-9]{2}%", token),
            "Expected a printed percentage with two decimals")
    factor = 1 + Q(token[:-1]) / 100
    require(factor > 0, "Invalid gross factor")
    return factor


@dataclass(frozen=True)
class Market:
    stock: Q
    bills: Q
    treasury: Q
    credit: Q
    idle: Q


def unpack(row, year):
    require(len(row) == 24 and row[0] == str(year), f"Missing or displaced year {year}")
    inflation = gross(row[17])
    reported = tuple(map(gross, row[18:22]))
    # Printed values can represent any rate within half a displayed unit.
    h = Q(1, 20_000)
    require(inflation > h, "Invalid inflation interval")
    for nominal, real in zip(map(gross, row[1:5]), reported, strict=True):
        require((nominal - h) / (inflation + h) <= real + h
                and (nominal + h) / (inflation - h) >= real - h,
                f"Nominal, real and inflation intervals incompatible in {year}")
    return Market(*reported, 1/inflation)


def schedule(m, plan, cost):
    """Return the deposit multiplier and the two annual net factors."""
    require(plan in PLANS and cost in COSTS, "Unknown plan or cost")
    if plan == "Cash":
        return Q(1), m.idle, m.idle
    upfront, one, mix = ((Q(998, 1000), Q(9975, 10000), Q(996, 1000))
                          if cost == "Base" else
                          (Q(99, 100), Q(99, 100), Q(9875, 10000)))
    if plan in ("Equity", "Reserve"):
        accum = m.stock * one
    elif plan == "Balanced":
        accum = (7*m.stock + 3*m.treasury) * mix / 10
    else:
        accum = (4*m.bills + 3*m.treasury + 3*m.credit) * mix / 10
    payouts = (7*m.stock + 3*m.bills) * mix / 10 if plan == "Reserve" else accum
    return upfront, accum, payouts


def change(series, start, cash):
    require(len(series) > 0, "Empty accumulation")
    index = series.index(max(series))  # exact equality, earliest tie
    year = start + index
    return (*series[:index], cash[year], *series[index+1:]), year


def reverse_sum(series, entry):
    """A dollar placed initially and a dollar placed at each close, at the handoff."""
    require(series and 0 < entry <= 1 and all(g > 0 for g in series), "Bad growth")
    at_start, at_ends = Q(1), Q(0)
    for g in reversed(series):
        at_ends += at_start
        at_start *= g
    return at_start * entry, at_ends * entry


def forward(series, entry, monthly, opening=40_000):
    balance = opening * entry
    for gross_factor in series:
        balance = balance * gross_factor + 12 * monthly * entry
    return balance


def checkpoints(factors):
    """At each check, wealth is (scale*B - load*annual_draw)/denom."""
    require(factors and all(f > 0 for f in factors), "Bad spending sequence")
    scale, load, denom = 1, 0, 1
    points = []
    for f in factors:
        load += denom
        points.append((scale, load, denom))
        scale *= f.numerator
        load *= f.numerator
        denom *= f.denominator
    points.append((scale, load, denom))
    return points


def maxima(capital, principal, points):
    """Integer cent ceilings. Every monthly cent costs 3/25 of a dollar annually."""
    require(capital >= 0 and principal >= 0 and len(points) > 1, "Bad floor inputs")
    a, b = capital.as_integer_ratio()
    low, keep = [], []
    for scale, load, denom in points:
        num = a * scale
        div = 3 * load * b
        low.append((25 * num) // div)
        keep.append((25 * (num - principal * denom * b)) // div)
    final_scale, final_load, final_denom = points[-1]
    final_keep_b = (25 * a * (final_scale - final_denom)) // (3 * final_load * b)
    limits = (min(low), min(keep), min(min(keep), final_keep_b))
    return tuple(c if c >= 0 else None for c in limits)


def survives(capital, principal, factors, kind, cents):
    """Independent direct recurrence in 1/25 dollar units, no interim rounding."""
    require(type(cents) is int and cents >= 0 and kind in TESTS, "Invalid withdrawal")
    opening, base = capital.as_integer_ratio()
    cash = 25 * opening
    denominator = base
    threshold = 0 if kind == "exhaustion" else 25 * principal
    for r in factors:
        cash -= 3 * cents * denominator
        if cash < threshold * denominator:
            return False
        cash *= r.numerator
        denominator *= r.denominator
    if cash < threshold * denominator:
        return False
    return kind != "both" or cash * base >= 25 * opening * denominator


def certify(capital, principal, factors, limits, counts):
    require(limits[0] is not None, "Exhaustion must allow no draws")
    require((limits[0] >= (limits[1] or 0) >= (limits[2] or 0))
            and (limits[1] is not None or limits[2] is None), "Unordered ceilings")
    for kind, ceiling in zip(TESTS, limits, strict=True):
        if ceiling is None:
            require(not survives(capital, principal, factors, kind, 0),
                    f"Incorrect null in {kind}")
            counts[kind + "_null"] += 1
        else:
            require(survives(capital, principal, factors, kind, ceiling)
                    and not survives(capital, principal, factors, kind, ceiling + 1),
                    f"Incorrect boundary in {kind}")
            counts[kind + "_max"] += 1
            if ceiling == 0:
                counts[kind + "_zero"] += 1


def display(value):
    with localcontext() as ctx:
        ctx.prec = 65
        return format(Decimal(value.numerator)/Decimal(value.denominator), ".18f")


def generate(markets, counts: Counter):
    """Never interpolate an absent year. Return derived account fields only."""
    require(tuple(markets) == DATES, "Inconsistent calendar")
    cash = {yr: m.idle for yr, m in markets.items()}
    for plan in PLANS:
        for cost in COSTS:
            rates = {yr: schedule(m, plan, cost) for yr, m in markets.items()}
            for path in PATHS:
                for years in TERMS:
                    for spend in RETIREMENTS:
                        for start in range(DATES[0], DATES[-1] - years - spend + 2):
                            switch = start + years
                            entry = rates[start][0]
                            acc = tuple(rates[k][1] for k in range(start, switch))
                            draw = tuple(rates[k][2] for k in range(switch, switch+spend))
                            removed = None
                            if path == "replace":
                                acc, removed = change(acc, start, cash)
                            lump, deposit = reverse_sum(acc, entry)
                            checks = checkpoints(draw)
                            for saving in SAVINGS:
                                principal = 40_000 + 12 * saving * years
                                capital = 40_000 * lump + 12 * saving * deposit
                                require(capital == forward(acc, entry, saving),
                                        "Independent growth recurrences differ")
                                limits = maxima(capital, principal, checks)
                                certify(capital, principal, draw, limits, counts)
                                counts["rows"] += 1
                                yield dict(zip(FIELDS, (
                                    plan, cost, path, years, spend, saving, start,
                                    removed, principal, display(capital), *limits), strict=True))
