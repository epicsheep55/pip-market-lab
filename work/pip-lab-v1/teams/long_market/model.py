"""Annual real-balance arithmetic. No network, orders, or external software."""
from __future__ import annotations

import hashlib
import html
import json
import math
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
FLOOR = 40_000.0
PAY = 48_000.0
PAYOUT = 20
AGES = (10, 20, 30, 40, 50)
FIRST = 1928
LAST = 2023
EPS = 1e-6
STRATEGIES = (
    "Cash", "Bills", "Treasury", "Baa", "Equity", "Gold", "House",
    "Balanced", "NoEquity", "FourWay", "Reserve",
)
STRATA = ("Base", "Stress")
ASSETS = ("Equity", "Bills", "Treasury", "Baa", "House", "Gold")
BLENDS = {
    "Balanced": {"Equity": 0.7, "Treasury": 0.3},
    "NoEquity": {"Bills": 0.4, "Treasury": 0.3, "Baa": 0.3},
    "FourWay": {"Equity": 0.25, "Bills": 0.25, "Treasury": 0.25, "Gold": 0.25},
    "SpendReserve": {"Equity": 0.7, "Bills": 0.3},
}
DIAGNOSTIC = ("Gold", "House", "FourWay")
COMMON_LAST = LAST - max(AGES) - PAYOUT + 1


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def pct(s):
    if s == "":
        return None
    if not re.fullmatch(r"-?\d+[.]\d\d%", s):
        raise ValueError("Unexpected rate, withhold cohort calculation")
    return int(s[:-1].replace(".", "")) / 10_000


def real_matches(nominal, inflation, real):
    half = 0.00005
    low = (1 + nominal - half) / (1 + inflation + half) - 1
    high = (1 + nominal + half) / (1 + inflation - half) - 1
    return real + half >= low - 1e-14 and real - half <= high + 1e-14


def table():
    raw = HERE / "private" / "histret.html"
    recorded = json.loads((HERE / "Source.json").read_text(encoding="utf-8"))
    assert sha(raw) == recorded["sha256"] and raw.stat().st_size == recorded["bytes"]
    markup = raw.read_bytes().decode("mac_roman")
    rows = []
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", markup, re.I | re.S):
        cells = re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.I | re.S)
        rows.append([" ".join(html.unescape(re.sub(r"<[^>]*>", "", cell)).split()) for cell in cells])
    header = rows[1]
    assert len(header) == 24 and rows[0][-1] == "Annual Real Returns"
    assert header[17:] == [
        "Inflation Rate", "S&P 500 (includes dividends)2", "3-month T. Bill (Real)",
        "!0-year T.Bonds", "Baa Corp Bonds", "Real Estate3", "Gold",
    ]
    assert header[1:7] == [
        "S&P 500 (includes dividends)", "3-month T.Bill", "US T. Bond (10-year)",
        "Baa Corporate Bond", "Real Estate", "Gold*",
    ]
    data, seen, spreads, fields = {}, set(), [], 0
    for cells in rows[2:]:
        if not cells or not cells[0]:
            continue
        y = int(cells[0])
        assert y not in seen and FIRST <= y <= LAST and len(cells) == 24
        seen.add(y)
        nominal = [pct(v) for v in cells[1:7]]
        inflation = pct(cells[17])
        real = [pct(v) for v in cells[18:]]
        values = nominal + [inflation] + real
        fields += sum(v is not None for v in values)
        if None in values:
            continue
        if min(values) <= -1:
            raise ValueError("Invalid gross factor")
        data[y] = dict(zip(ASSETS, (1 + v for v in real)))
        data[y]["Cash"] = 1 / (1 + inflation)
        for n, r in zip(nominal, real):
            assert real_matches(n, inflation, r), (y, "inconsistent rates")
            spreads.append(abs((1 + n) / (1 + inflation) - 1 - r) * 10_000)
    audit = {
        "header_years": "1928-2022 (outdated)",
        "first": FIRST, "last": LAST, "dated_rows": len(seen), "complete_years": len(data),
        "selected_fields": fields, "real_rounding_agreements": len(spreads),
        "max_discrepancy_bp": round(max(spreads), 6),
        "missing_years": sorted(set(range(FIRST, LAST+1))-set(data)),
    }
    return data, audit


def haircut(strategy, cost):
    k = STRATA.index(cost)
    return {
        "Cash": (0, 0), "House": (.08, .12), "Gold": (.01, .03),
    }.get(strategy, (.002, .01))[k]


def net(row, strategy, cost, spending):
    k = STRATA.index(cost)
    if strategy == "Reserve":
        strategy = "SpendReserve" if spending else "Equity"
    if strategy in BLENDS:
        weights = BLENDS[strategy]
        assert math.isclose(sum(weights.values()), 1)
        return sum(row[name] * weight for name, weight in weights.items()) * (1 - (.004, .0125)[k])
    fee = {"Cash": (0, 0), "House": (.01, .02), "Gold": (.005, .015)}.get(
        strategy, (.0025, .01)
    )[k]
    return row[strategy] * (1-fee)


def accumulation(factors, cut):
    peak = prior = FLOOR
    w = FLOOR * (1 - cut)
    worst = math.inf
    drawdown = losses = streak = 0
    first = triple = average = level = None
    for age, f in enumerate(factors, 1):
        w *= f
        gain = w - prior
        losses += int(gain < -EPS)
        worst = min(gain, worst)
        peak = max(peak, w)
        drawdown = max(drawdown, 1 - w / peak)
        hit = gain >= PAY - EPS
        streak = streak + 1 if hit else 0
        if hit and first is None:
            first = age
        if streak == 3 and triple is None:
            triple = age
        if average is None and w >= FLOOR + PAY * age - EPS:
            average = age
        if level is None and w >= 160_000 - EPS:
            level = age
        prior = w
    return dict(first_gain=first, first_three=triple, first_average=average,
                first_160k=level, growth_end=w, growth_losses=losses, worst_gain=worst,
                drawdown=drawdown)


def bounds(w, factors):
    """State after i years = scale * start - burden * constant beginning-of-year draw."""
    scale, burden = 1.0, 0.0
    caps, reqs = [], []
    for f in factors:
        burden += 1
        caps.append((scale*w - FLOOR) / burden)
        reqs.append((FLOOR + burden*PAY) / scale)
        scale *= f
        burden *= f
        caps.append((scale*w - FLOOR) / burden)
        reqs.append((FLOOR + burden*PAY) / scale)
    caps.append(((scale - 1) * w) / burden)
    capacity = min(caps)
    required_floor = max(reqs)
    required_capital = max(required_floor, burden*PAY/(scale-1)) if scale > 1 else None
    return (max(0., capacity) if capacity >= -EPS else None), required_floor, required_capital


def forward(w, payout, factors, preserve):
    """Hypothetical constant draw with no cap, exclusively to audit the hindsight equations."""
    target = w
    worst = math.inf
    for f in factors:
        w -= payout
        worst = min(worst, w-FLOOR)
        w *= f
        worst = min(worst, w-FLOOR)
    return min(worst, w-target) if preserve else worst


def verified_bounds(w, factors):
    capacity, required_floor, required_capital = bounds(w, factors)
    if capacity is None:
        assert forward(w, 0, factors, True) < EPS
    else:
        assert abs(forward(w, capacity, factors, True)) <= EPS * max(1, w / 1e6)
        assert forward(w, capacity + .01, factors, True) < -EPS
    assert abs(forward(required_floor, PAY, factors, False)) < EPS * max(1, required_floor/1e6)
    if required_capital is not None:
        assert abs(forward(required_capital, PAY, factors, True)) < EPS * max(1, required_capital/1e6)
    else:
        assert math.prod(factors) <= 1 + EPS
    return dict(capacity=capacity, required_floor=required_floor, required_capital=required_capital)


def payout(w, factors):
    growth_end = w
    paid = gains = 0.
    low = math.inf
    full = partial = zero = streak = longest = earned = 0
    for f in factors:
        distribution = min(PAY, max(w - FLOOR, 0.))
        paid += distribution
        if distribution >= PAY - EPS:
            full += 1
            streak += 1
            longest = max(longest, streak)
        else:
            streak = 0
            if distribution <= EPS:
                zero += 1
            else:
                partial += 1
        residual = w - distribution
        assert residual >= -EPS
        if distribution:
            assert residual >= FLOOR - EPS
        w = residual * f
        gains += w-residual
        low = min(low, w)
        earned += int(w-residual >= PAY - EPS)
    n = len(factors)
    assert full + partial + zero == n
    kept = full == n and low >= FLOOR - EPS
    capital = kept and w >= growth_end - EPS
    every = capital and earned == n
    assert abs(growth_end + gains - paid - w) < EPS * max(1., w / 1e6)
    result = dict(full=full, partial=partial, zero=zero, streak=longest, paid=paid, end=w,
                  spend_earned=earned, low_close=low, floor_kept=int(kept), capital_kept=int(capital),
                  every_year=int(every), profit=w+paid-FLOOR)
    result.update(verified_bounds(growth_end, factors))
    assert kept == (growth_end >= result["required_floor"] - EPS)
    assert capital == (result["capacity"] is not None and result["capacity"] >= PAY - EPS)
    assert capital == (result["required_capital"] is not None and growth_end >= result["required_capital"] - EPS)
    return result


def cohort(factors, strategy, cost, growth, start, removed=None, adverse=None):
    growth_data = accumulation(factors[:growth], haircut(strategy, cost))
    spending_data = payout(growth_data["growth_end"], factors[growth:])
    return dict(strategy=strategy, cost=cost, growth=growth, start=start, removed=removed,
                **growth_data, **spending_data, adverse=adverse)


def enumerate_paths(data):
    entries, omitted = [], []
    for growth in AGES:
        count = growth + PAYOUT
        for start in range(FIRST, LAST - count + 2):
            years = range(start, start+count)
            missing = sorted(set(years) - set(data))
            if missing:
                omitted.append(dict(start=start, growth=growth, missing=missing))
                continue
            for strategy in STRATEGIES:
                for cost in STRATA:
                    factors = [net(data[y], strategy, cost, y >= start + growth) for y in years]
                    entries.append(cohort(factors, strategy, cost, growth, start))
                    peak = factors.index(max(factors))
                    replace = data[start+peak]["Cash"]
                    adverse = int(replace < factors[peak] - 1e-14)
                    factors[peak] = replace
                    entries.append(cohort(factors, strategy, cost, growth, start, start+peak, adverse))
    return entries, omitted
