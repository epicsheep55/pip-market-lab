"""UTC decision-day coverage, with observed prefixes separate from planned delays."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta, UTC
from itertools import product


START = {"full": datetime(2025, 8, 1, tzinfo=UTC), "restart": datetime(2026, 8, 1, tzinfo=UTC)}
END = datetime(2026, 12, 1, tzinfo=UTC)
POLICIES = ("one", "two", "odd", "even")
KEYS = set(product(START, ("kucoin", "binance"), ("0", "200")))


def _iso(t):
    return t.strftime("%Y-%m-%dT%H:00Z")


def _grid(start, end):
    result = []
    t = start
    while t < end:
        odd = 2 if t.day in range(1, 32, 2) else 1
        lags = dict(one=1, two=2, odd=odd, even=3-odd)
        result.append((_iso(t), lags, {h: _iso(t + timedelta(hours=h)) for h in (1, 2)}))
        t += timedelta(hours=6)
    return result


def _calendar(grid, legs):
    if set(legs) != {1, 2} or any(len(v["reviews"]) != len(grid) for v in legs.values()):
        raise ValueError("incomplete source grids")
    calendar = []
    for (d, lags, entries), a, b in zip(grid, legs[1]["reviews"], legs[2]["reviews"], strict=True):
        if (a["decision"] != d or b["decision"] != d or a["symbol"] != b["symbol"]
                or lags["odd"] + lags["even"] != 3):
            raise ValueError("mismatched source calendar or nominations")
        calendar.append((d, a["symbol"], lags, entries))
    return calendar


def _path(calendar, policy, path):
    reviews, sales, halt = path["reviews"], path["sales"], path["halt"]
    n = len(reviews)
    if (n > len(calendar) or halt != (calendar[n][0] if n < len(calendar) else "")
            or bool(halt) != (path["cash"] is None)):
        raise ValueError("invalid observed prefix")
    scheduled = Counter()
    planned_late_dates, seen_late_dates = set(), set()
    purchased = {}
    months = defaultdict(lambda: Counter(sales=0, delay_sales=0))
    for i, (d, symbol, lags, entries) in enumerate(calendar):
        lag = lags[policy]
        late = lag == 2
        scheduled["delay_reviews"] += late
        scheduled["delay_nominations"] += bool(symbol) and late
        if late:
            planned_late_dates.add(d[:10])
        if i >= n:
            continue
        r = reviews[i]
        if (r["decision"], r["symbol"], r["lag"]) != (d, symbol, str(lag)):
            raise ValueError("decision, nomination or assigned lag mismatch")
        if (not symbol) != (r["status"] == "blank"):
            raise ValueError("blank review status mismatch")
        c = months[d[:7]]
        c["reviews"] += 1
        c["nominations"] += bool(symbol)
        c["delay_reviews"] += late
        c["delay_nominations"] += bool(symbol) and late
        if late:
            seen_late_dates.add(d[:10])
        if r["status"] == "bought":
            purchased[d] = symbol, str(lag), entries[lag]
    days = set()
    delayed_sales = 0
    for s in sales:
        d = s["decision"]
        if purchased.pop(d, None) != (s["symbol"], s["lag"], s["entry"]):
            raise ValueError("sale missing its assigned purchase or wrong entry hour")
        delayed_sales += s["lag"] == "2"
        days.add(s["entry"][:10])
        months[d[:7]]["sales"] += 1
        months[d[:7]]["delay_sales"] += s["lag"] == "2"
    if purchased:
        raise ValueError("missing funded sale")

    def neighbors(dates):
        return sum((datetime.fromisoformat(day) - timedelta(days=1)).date().isoformat() in dates
                   for day in dates)

    total = sum(months.values(), Counter())
    return dict(review_n=n, delay_reviews=total["delay_reviews"],
                delay_nominations=total["delay_nominations"], delay_sales=delayed_sales,
                sale_days=len(days), adjacent_delay_days=neighbors(seen_late_dates),
                halt=halt, observed_only=bool(halt), nominations=total["nominations"],
                planned_delay_reviews=scheduled["delay_reviews"],
                planned_delay_nominations=scheduled["delay_nominations"],
                planned_adjacent_delay_days=neighbors(planned_late_dates),
                monthly={m: dict(c) for m, c in months.items()})


def analyze(cases, paths):
    if cases.keys() != KEYS or paths.keys() != {(*k, p) for k in KEYS for p in POLICIES}:
        raise ValueError("expected eight complete source pairs and 32 paths")
    grids = {w: _grid(start, END) for w, start in START.items()}
    result = {}
    for k in sorted(KEYS):
        calendar = _calendar(grids[k[0]], cases[k])
        reports = {p: _path(calendar, p, paths[*k, p]) for p in POLICIES}
        for name in ("planned_delay_reviews", "planned_delay_nominations"):
            if reports["odd"][name] + reports["even"][name] != reports["two"][name]:
                raise ValueError("inverse assignment discrepancy")
        for p in POLICIES:
            result["|".join((*k, p))] = reports[p]
    return result
