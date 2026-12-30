"""Pure rational reference for a single frozen lot and separate exit alternatives."""
from fractions import Fraction as F
from math import ceil, floor
from typing import NamedTuple
import re


SCALE = {"BTC-USD": 10**8, "ETH-USD": 10**6, "SOL-USD": 10**3}


def number(s):
    if type(s) is not str or not re.fullmatch(r"(?:[1-9][0-9]{0,14}|0)(?:\.[0-9]{1,18})?", s):
        raise ValueError("decimal")
    v = F(s)
    if v <= 0:
        raise ValueError("nonpositive")
    return v


class Entry(NamedTuple):
    scale: int
    units: int
    gross: F
    debit_cents: int
    bps: int


class Exit(NamedTuple):
    units: int
    left: int
    gross: F
    credit_cents: int
    levels: tuple
    pnl_cents: int | None


def budget_cents(capital, percent):
    if capital not in (8, 40000) or percent not in (10,100):
        raise ValueError("budget")
    return capital*percent//3


def buy(earlier, capital, percent, bps):
    if type(bps) is not int or bps not in (60, 120):
        raise ValueError("side fee")
    scale = SCALE[earlier["market"]]
    price = number(earlier["ask"])
    available = floor(number(earlier["ask_size"])*scale)
    sleeve = budget_cents(capital,percent)
    cents_per_step = price * F(10_000+bps, 100*scale)
    units = min(available, floor(sleeve/cents_per_step))
    gross = units*price/scale
    if gross < 10:
        return Entry(scale,0,F(0),0,bps)
    paid = ceil(units*cents_per_step)
    assert 0 < paid <= sleeve and units <= available
    assert units == available or ceil((units+1)*cents_per_step) > sleeve
    return Entry(scale,units,gross,paid,bps)


def _levels(rows):
    if type(rows) is not list or not rows:
        raise ValueError("depth")
    parsed = []
    for row in rows:
        if type(row) is not list or len(row) != 2:
            raise ValueError("level")
        px, sz = map(number,row)
        if parsed and px >= parsed[-1][0]:
            raise ValueError("order_or_duplicate")
        parsed.append((px,sz))
    return parsed


def weighted_ok(best, fills):
    n = sum(units for _,units in fills)
    return n > 0 and sum(px*units for px,units in fills)*100 >= 99*best*n


def sell(entry, later_bids, *, top_only=False):
    unpriced = Exit(0,entry.units,F(0),0,(),None)
    if later_bids is None or entry.units == 0:
        return unpriced
    ladder = _levels(later_bids)
    best = ladder[0][0]
    remaining = entry.units
    used = {}
    for idx, (price,available) in enumerate(ladder[:1] if top_only else ladder[:32]):
        if not remaining or price*100 < best*99:
            break
        units = min(remaining, floor(available*entry.scale))
        if units:
            assert idx not in used
            used[idx] = (price,units)
            remaining -= units
    gross = sum((p*n for p,n in used.values()), F(0))/entry.scale
    if gross < 10:
        return unpriced
    assert weighted_ok(best, used.values())
    assert sum(n for _,n in used.values()) + remaining == entry.units
    credit = floor(gross*F(10_000-entry.bps,100))
    return Exit(entry.units-remaining, remaining, gross, credit, tuple(used),
                None if remaining else credit-entry.debit_cents)


def clock_ok(first_source_us, first_seen_ns, later_source_us, later_seen_ns):
    if not all(type(t) is int and t>0 for t in (first_source_us,first_seen_ns,later_source_us,later_seen_ns)):
        return False
    s0,s1 = first_source_us*1000,later_source_us*1000
    return (0<=first_seen_ns-s0<=15_000_000_000 and 0<=later_seen_ns-s1<=15_000_000_000
            and all(900_000_000_000<=gap<=1_200_000_000_000 for gap in (s1-s0,later_seen_ns-first_seen_ns)))
