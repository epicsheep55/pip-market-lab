"""Joint PIP-388 winners at three levels of purchase identity."""
from collections import defaultdict
from decimal import Decimal, localcontext
from itertools import product


WINDOWS = ("full", "restart")
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")


def _events(rows):
    daily = defaultdict(Decimal)
    entries, winning_entries, winning_exits = set(), set(), set()
    for r in rows:
        entry, coin, end = r["entry"], r["symbol"], r["exit"]
        key = entry, coin
        if not all((entry, coin, end)) or entry > end or key in entries:
            raise ValueError("incomplete or duplicate sale")
        amount = Decimal(r["credit"]) - Decimal(r["debit"])
        if not amount.is_finite() or amount != Decimal(r["net"]):
            raise ValueError("inconsistent recorded net")
        entries.add(key)
        daily[entry[:10]] += amount
        if amount > 0:
            winning_entries.add(key)
            winning_exits.add((entry, coin, end))
    return dict(dates=set(daily), win_dates={d for d, net in daily.items() if net > 0},
                win_entries=winning_entries, win_exits=winning_exits)


def _joint(panels):
    def common(field):
        return len(set.intersection(*(p[field] for p in panels)))

    return dict(union_n=len(set.union(*(p["dates"] for p in panels))),
                common_n=common("dates"), win_dates=common("win_dates"),
                win_entries=common("win_entries"), win_exits=common("win_exits"))


def analyze(cases):
    if set(cases) != set(product(WINDOWS, FEEDS, FEES)):
        raise ValueError("expected both feeds and charges at each start")
    with localcontext() as ctx:
        ctx.prec = 64
        events = {key: _events(rows) for key, rows in cases.items()}
        return {window + "|" + fee: _joint([events[window, feed, charge]
                                           for feed, charge in product(FEEDS, FEES)
                                           if fee == "all" or charge == fee])
                for window, fee in product(WINDOWS, (*FEES, "all"))}
