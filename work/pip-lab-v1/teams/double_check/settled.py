"""Settlement measurements and illustrative whole-balance arithmetic."""
from dataclasses import dataclass
from datetime import datetime, UTC
from decimal import Decimal as D, localcontext, ROUND_CEILING
from math import floor, isfinite
from pathlib import Path
from struct import Struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from freeze import LAB, load, require, sha

START = 8_000_000
GOAL = 2 * START
FIXED = 3_100
HOUR = 3_600
BAR = Struct("<7d")


def instant(ym):
    return int(datetime.fromisoformat(ym + "-01").replace(tzinfo=UTC).timestamp())


def ym(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m")


def utc(t):
    return "" if t is None else datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%d %H:%M")


def money(x):
    return "" if x is None else f"{D(x) / 1_000_000:.6f}"


def pct(delta, base):
    return None if not base or delta is None else f"{100 * D(delta) / base:.10f}"


def price_net(principal, ratio):
    require(type(principal) is int and principal > 0 and isfinite(ratio) and ratio >= 0, "positive prices")
    return floor(principal * (9980 / 10000) ** 2 * ratio) - principal - 2 * FIXED


def ticket(equity, growth):
    if growth:
        amount = 10_000 * (equity * 62 // 8_000_000)
    else:
        ceiling = min(820_000, equity // 10)
        amount = min(620_000, 10_000 * ((ceiling - 2 * FIXED) // 10_000))
    reason = "minimum" if amount < 420_000 else "limit" if amount + 2 * FIXED > equity // 10 else "allow"
    return amount, reason


class Bars:
    def __init__(self, group):
        data = LAB / "inputs"
        attrs = load(data / (group + ".json"))
        path = data / (group + ".bin")
        require(sha(path) == attrs["sha"] and attrs["group"] == group, "market")
        self.start, self.hours = attrs["start"], attrs["hours"]
        self.syms = attrs["symbols"]
        self.data = path.read_bytes()
        require(len(self.data) == len(self.syms) * self.hours * BAR.size, "tape length")
        require(len(set(self.syms)) == 7 and attrs["end"] == self.start + self.hours * HOUR, "series")
        self.sol, = [name for name in self.syms if name[:-4] == "SOL"]

    def bar(self, symbol, time):
        period, spare = divmod(time - self.start, HOUR)
        require(not spare and 0 <= period < self.hours, "time")
        data = BAR.unpack_from(self.data, (self.syms.index(symbol) * self.hours + period) * BAR.size)
        return data[0], data[2]

    def buy_hold(self, left, right):
        buy, sell = self.bar(self.sol, left + HOUR)[0], self.bar(self.sol, right - HOUR)[0]
        return START + price_net(620_000, sell / buy) if min(buy, sell) > 0 else None


def original_ratio(tape, symbol, decision, hours):
    entry = decision + HOUR
    when = entry + hours * HOUR
    opening = tape.bar(symbol, entry)[0]
    if opening <= 0:
        return ("no_entry", entry, None)
    for tick in range(entry, when, HOUR):
        price, low = tape.bar(symbol, tick)
        if price <= 0:
            return ("unpriced", tick, None)
        if low <= 0.85 * opening:
            return ("stop", tick, min(0.85, price / opening))
    sale = tape.bar(symbol, when)[0]
    return ("time", when, sale / opening) if sale > 0 else ("unpriced", when, None)


@dataclass(frozen=True)
class Lot:
    decision: int
    symbol: str
    stake: int
    role: int
    when: int
    kind: str
    ratio: float | None
    net: int | None

    @property
    def closed(self):
        return self.kind in ("time", "stop")


def milestones(start, series):
    marked = [(start, START)]
    draw = 0
    high = low = top = 0
    hit = None
    for when, net in series:
        require(type(net) is int and type(when) is int and when > marked[-1][0], "settlement sequence")
        value = marked[-1][1] + net
        require(value >= 0, "negative")
        marked.append((when, value))
        if value > marked[top][1]:
            top = len(marked) - 1
        if marked[top][1] - value > draw:
            draw = marked[top][1] - value
            high, low = top, len(marked) - 1
        if value >= GOAL and hit is None:
            hit = when
    recovered = next((t for t,v in marked[low+1:] if v >= marked[high][1]), None) if draw else None
    return dict(n=len(series), first=marked[1][0] if series else None, last=marked[-1][0] if series else None,
                peak=marked[top][1], peak_time=marked[top][0], high_before_draw=marked[high][1], high_time=marked[high][0],
                low=marked[low][1], low_time=marked[low][0], draw=draw, recovered=recovered, prefix=marked[-1][1],
                doubled=hit)


def measure(start, right, lots, hold_sol, source_gap=None):
    settled = START
    prior = start - 1
    canceled = []
    unknown = None
    debit, held = 0, 0
    records, details = [], []
    for lot in lots:
        require(unknown is None and prior < lot.decision < lot.when < right, "lot chronology")
        require(lot.kind in ("no_entry", "time", "stop", "unpriced"), "kind")
        require((lot.net is not None) == (lot.ratio is not None) == lot.closed, "priced")
        require(lot.stake + 2*FIXED <= settled // 10 and lot.stake >= 420_000 and lot.stake % 10_000 == 0, "affordability")
        prior = lot.when
        if lot.closed:
            require(lot.net == price_net(lot.stake, lot.ratio), "full precision")
            settled += lot.net
            details.append([lot.decision, lot.symbol, lot.stake, lot.when, lot.kind, lot.net, settled, lot.role])
            records.append((lot.when, lot.net))
        elif lot.kind == "no_entry":
            canceled.append(lot.when)
        else:
            unknown = lot.when
            held, debit = lot.stake, lot.stake + FIXED
    if source_gap is not None:
        require(unknown is None and prior < source_gap < right, "source gap")
        unknown = source_gap
    end = settled if unknown is None else None
    stats = milestones(start, records)
    stats.update(end=end, unknown=unknown, canceled=len(canceled), hold_sol=hold_sol)
    gap = min(canceled + ([unknown] if unknown is not None else []), default=None)
    strict = milestones(start, [(t, v) for t, v in records if gap is None or t < gap])
    best = max([0] + [v for t, v in records])
    index = next((i for i, (_,v) in enumerate(records) if v == best and v > 0), None)
    without = milestones(start, [pair for i,pair in enumerate(records) if i != index]) if end is not None else None
    require(settled == stats["prefix"] and sum(v for t,v in records) == settled - START, "identity")
    if without is not None:
        require(without["prefix"] == end - best, "omission")
    regime = "source_censored" if source_gap is not None else "open_unknown" if unknown is not None else "canceled_only" if canceled else "complete"
    details_by_role = dict(start=start, stop_exclusive=right, status=regime, gap=gap, cancellations=canceled,
        strict=strict, missing_principal=held, open_debit=debit, outside_cash=settled-debit, reserved_sale_fee=FIXED if held else 0,
        status_16="reached" if stats["doubled"] is not None else "unknown" if unknown is not None else "not_reached",
        peak_hours=(stats["peak_time"]-start)//HOUR, first_hit_hours=(stats["doubled"]-start)//HOUR if stats["doubled"] else None,
        peak_remaining=max(0,GOAL-stats["peak"]), settled_draw_pct=pct(stats["draw"], stats["high_before_draw"]),
        recover_from_low_pct=pct(stats["draw"], stats["low"]),
        recovered_hours=(stats["recovered"]-stats["low_time"])//HOUR if stats["recovered"] is not None else None,
        regain_start_pct=pct(max(0,START-end),end) if end is not None else None,
        reach_target_pct=pct(max(0,GOAL-end),end) if end is not None else None, below_100=stats["n"] < 100,
        positive_best=best, without_top=without, observations=details,
        stop_count=sum(z.kind=="stop" for z in lots), stake_min=min((z.stake for z in lots if z.kind!="no_entry"),default=None),
        stake_max=max((z.stake for z in lots if z.kind!="no_entry"),default=None))
    return stats, details_by_role


def illustrations():
    with localcontext() as ctx:
        ctx.prec = 70
        def fmt(x):
            return f"{x:.14f}"
        months, deadlines = [], []
        for percent in (1, 2, 5):
            factor = 1 + D(percent) / 100
            interval = D(2).ln() / factor.ln()
            whole = int(interval.to_integral_value(rounding=ROUND_CEILING))
            first = 8 * factor ** whole
            prior = 8 * factor ** (whole - 1)
            require(prior < 16 <= first, "whole-month boundary")
            months.append(dict(net_pct=percent, months=fmt(interval), days=fmt(interval*365/12), credits=whole,
                               days_if_monthly=fmt(D(whole)*365/12), preceding_dollars=fmt(prior), crossing_dollars=fmt(first)))
        for days in (30,90,365):
            daily = (D(2).ln()/days).exp()
            monthly = (D(2).ln()*365/(12*days)).exp()
            require(abs(daily**days-2) < D("1e-64"), "daily identity")
            deadlines.append(dict(days=days, net_required_pct=100, flat_dollars_per_day=fmt(D(8)/days),
                                  daily_pct=fmt(100*(daily-1)), equivalent_monthly_pct=fmt(100*(monthly-1))))
        return dict(year_days=365, months_year=12, steady=months, deadlines=deadlines)
