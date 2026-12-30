"""In-memory cohort accounting. Observations use ratios and short market aliases."""
from dataclasses import dataclass
from statistics import median

from . import day_bridge as db
from .cost_floor import model
from .policy import compare
from .schema import APPROVALS, VETOES, Market, finite, roster


@dataclass(frozen=True, slots=True)
class Observation:
    market: Market
    cycle: int
    at: int
    yes: tuple[str, ...]
    price: float
    quoted_at: int | None = None
    reverse_ratio: float | None = None
    fee_fraction: float | None = None

    def __post_init__(self):
        if (type(self.market) is not Market or type(self.cycle) is not int or self.cycle < 0
                or type(self.at) is not int or not finite(self.at, 1) or type(self.yes) is not tuple
                or not finite(self.price) or self.price <= 0 or not VETOES <= roster(self.yes)):
            raise ValueError("Invalid observation or missing control roles")
        values = self.quoted_at, self.reverse_ratio, self.fee_fraction
        if any(x is not None for x in values) and not (
                type(self.quoted_at) is int and 0 < self.quoted_at <= self.at <= self.quoted_at + 60
                and finite(self.reverse_ratio) and self.reverse_ratio > 0 and finite(self.fee_fraction, 0, 1)):
            raise ValueError("Incomplete or stale cost evidence")


@dataclass(frozen=True, slots=True)
class Series:
    market: Market
    interval: int
    through: int
    rows: tuple


@dataclass(frozen=True, slots=True)
class Evidence:
    """Optional decision-time checks keyed by market and review cycle."""
    checks_complete: bool | None = None
    adverse: bool | None = None
    affordable: bool | None = None
    organic: object | None = None
    proof: tuple | None = None


def candles(series, market, minutes):
    """An absent series is a gap. A mismatched series is rejected."""
    if type(minutes) is not int or minutes not in (1, 5):
        raise ValueError("Unexpected candle interval")
    if series is None:
        return {}
    if (type(series) is not Series or type(market) is not Market or series.market != market
            or series.interval != minutes * 60 or type(series.through) is not int):
        raise ValueError("Mismatched price series")
    bars = db.validate_bars(series.rows, series.interval)
    if any(t + series.interval > series.through for t in bars):
        raise ValueError("A price bar was still open")
    return bars


def forward(row, bars, horizon):
    """Fixed closing mark. A missing interval cannot establish the intervening path."""
    if type(horizon) is not int or horizon not in (5, 15):
        raise ValueError("Unknown horizon")
    start = row.at // 60 * 60
    end = start + (horizon - 1) * 60
    if end not in bars:
        return None
    ratio = bars[end]["c"] / row.price
    estimate = None if row.reverse_ratio is None else 100 * (row.reverse_ratio * ratio - 2 * row.fee_fraction - 1)
    return dict(move=100 * (ratio - 1), net=estimate, continuous=bool(db.block(bars, start, horizon, 60)),
                elapsed=end + 60 - row.at, quote_observed=False)


def costs(plan, unit_value, **scenario):
    """Compare three hypothetical setup cases without combining them."""
    cases = {}
    for label, new_asset, new_bridge in (("both", True, True), ("asset", True, False), ("neither", False, False)):
        c = model(plan, unit_value, new_asset=new_asset, new_bridge=new_bridge, **scenario)
        cases[label] = dict(breakeven=c.quote_move_pct, passes=c.immediate_cushion_ceiling > 0,
                            stop_pct=c.trigger_stop_pct, target_pct=c.trigger_first_pct, same_size=c.same_notional)
    return cases


def fact_check(rows, *, expected=None):
    if expected is not None and (type(expected) is not int or len(rows) != expected):
        raise ValueError("Incomplete cohort")
    seen = set()
    for row in rows:
        if type(row) is not Observation or (row.market.mint, row.cycle) in seen:
            raise ValueError("Invalid observation or repeated market review")
        seen.add((row.market.mint, row.cycle))


def independent(records, seconds=900):
    """Count the earliest observation and suppress overlapping looks at the same asset."""
    if type(seconds) is not int or seconds <= 0:
        raise ValueError("Use a positive separation")
    last = {}
    for row in sorted(records, key=lambda r: (r.at, r.market.mint, r.cycle)):
        if row.market.mint in last and row.at - last[row.market.mint] < seconds:
            continue
        last[row.market.mint] = row.at
        yield row


def _summarize(group, readings):
    summary = dict(n=len(group), assets=len({r.market.mint for r in group}))
    for key in ("five", "fifteen"):
        seen = [readings[r][key] for r in group if readings[r][key] is not None]
        net = [x["net"] for x in seen if x["net"] is not None]
        summary[key] = dict(seen=len(seen), missing=len(group) - len(seen),
                            continuous=sum(x["continuous"] for x in seen), priced_costs=len(net),
                            cleared=sum(change > 0 for change in net),
                            median_change=median(x["move"] for x in seen) if seen else None,
                            median_net=median(net) if net else None)
    return summary


def run(rows, series, *, expected=None, evidence=None):
    """Aggregate study counts only. Future marks never enter the decision features."""
    rows = tuple(rows)
    fact_check(rows, expected=expected)
    evidence = {} if evidence is None else evidence
    if (type(evidence) is not dict or not evidence.keys() <= {(r.market, r.cycle) for r in rows}
            or not all(type(value) is Evidence for value in evidence.values())):
        raise ValueError("Unmatched comparison evidence")
    charts = {}
    for item in series:
        if type(item) is not Series or (item.market, item.interval) in charts:
            raise ValueError("Invalid or repeated series")
        charts[item.market, item.interval] = candles(item, item.market, item.interval // 60)
    readings = {}
    keys = set()
    for r in rows:
        earlier = charts.get((r.market, 300), {})
        later = charts.get((r.market, 60), {})
        features = db.market_read(earlier, r.at)
        evidence_row = evidence.get((r.market, r.cycle), Evidence())
        trial = compare(dict(market=r.market, at=r.at, yes=r.yes, adverse=evidence_row.adverse,
                             checks_complete=evidence_row.checks_complete), features,
                        organic=evidence_row.organic, proof=evidence_row.proof, affordable=evidence_row.affordable)
        if trial["count"] >= APPROVALS:
            keys.add((r.market.mint, features["cutoff"]))
        readings[r] = dict(control=trial["control"], comparison=trial["challenger"],
                           five=forward(r, later, 5), fifteen=forward(r, later, 15))
    eights = [r for r in rows if len(r.yes) == 8]
    nines = [r for r in rows if len(r.yes) == 9]
    groups = dict(all=rows, eights=eights, episodes=list(independent(eights)),
                  nines=nines, nines_episodes=list(independent(nines)))
    return dict(reviews=len(rows), control=sum(t["control"] for t in readings.values()),
                distinct_levels=len(keys), comparison=sum(t["comparison"] for t in readings.values()),
                case_stats={k: _summarize(group, readings) for k, group in groups.items()})
