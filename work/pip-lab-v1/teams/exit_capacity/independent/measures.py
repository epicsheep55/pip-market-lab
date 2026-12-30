"""Economic checks from the independent event stream."""
from collections import defaultdict
from datetime import UTC, datetime

from archive import H, START, FEE, N, ensure
from calculate import PAR, ZERO, Replay


def utc_month(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m")


def drawdown(values):
    peak = loss = fraction = ZERO
    for value in values:
        if value is None:
            return None
        peak = max(peak, value)
        loss = max(loss, peak-value)
        fraction = max(fraction, (peak-value)/peak)
    return dict(peak=peak, max_dollars=loss, max_fraction=fraction)


def window(run, start, end):
    # Reprice only the sold quantity and recover each gain from unadjusted opens.
    buys = {e.D: e for e in run.events if e.kind == "buy"}
    sales = [e for e in run.events if e.kind == "sell" and start <= e.t < end]
    closed = [e for e in sales if e.left == 0]
    counter = defaultdict(lambda: ZERO)
    by_asset = defaultdict(lambda: ZERO)
    for e in sales:
        buy = buys[e.D]
        bars = run.data[e.symbol]
        raw_buy, raw_exit = bars[buy.t].open, bars[e.t].open
        gross = (raw_exit - raw_buy) * e.qty
        friction = ((buy.px - raw_buy) + (raw_exit - e.px)) * e.qty
        fees = (buy.px + e.px) * FEE * e.qty
        ensure(gross - friction - fees == run.dollars[e.t, e.symbol], "cost split")
        counter["open_move"] += gross
        counter["adverse_and_ticks"] += friction
        counter["fees"] += fees
        by_asset[e.symbol] += gross - friction - fees
    initial, final = run.history[start], run.history[end]
    income = final.settled - initial.settled
    ensure(sum(by_asset.values(), ZERO) == income, "unreconciled p&l")
    times = range(start, end+H, H)
    return dict(
        opening=initial.settled, free=final.cash, settled=final.settled, marked=final.marked,
        remaining=final.open_units, unreturned_cost=final.settled-final.cash,
        queued=final.queued, partial=final.partial, net=income,
        closed=len(closed), stops=sum(e.reason=="stop" for e in closed),
        buy_count=sum(start <= e.t < end for e in buys.values()),
        filled=sum(e.qty>0 for e in sales),
        no_fill=sum(not e.qty for e in sales),
        partial_orders=sum(bool(e.qty and e.left) for e in sales),
        max_delay_hours=max((run.delay[e.t, e.symbol] for e in sales), default=0),
        deferred_count=len({e.D for e in sales if e.left}),
        by_asset=dict(by_asset), realized_costs=dict(counter),
        settled_drawdown=drawdown(run.history[t].settled for t in times),
        marked_drawdown=drawdown(run.history[t].marked for t in times))


def groups(run, end):
    entries = {e.D: e.symbol for e in run.events if e.kind == "buy" and e.t < end}
    names = {k: defaultdict(lambda: ZERO) for k in ("asset", "trade", "month")}
    related = defaultdict(set)
    for e in run.events:
        if e.kind != "sell" or e.t >= end or not e.qty:
            continue
        month = utc_month(e.t)
        for attr, key in (("asset", e.symbol), ("trade", e.D), ("month", month)):
            names[attr][key] += run.dollars[e.t, e.symbol]
            related[attr, key].add(e.D)
    for attr, contributions in names.items():
        possible = [k for k, n in contributions.items() if n > 0]
        key = min(possible, key=lambda k: (-contributions[k], k)) if possible else None
        excluded = related[attr, key]
        # Omitting an asset excludes even the still-open purchases in that name.
        if attr == "asset" and key:
            excluded = {d for d, s in entries.items() if s == key}
        kept = {d: s for d, s in entries.items() if d not in excluded}
        yield attr, key, contributions.get(key, ZERO), sorted(excluded), kept


def challenge(run, end):
    out = {}
    for field, key, dollars, omitted, kept in groups(run, end):
        trial = Replay(run.data, run.constraints, run.signal, run.slots,
                       run.bp, "patient" if run.limited else "immediate")
        trial.replay(end=end, admissions=kept)
        bought = {e.D for e in trial.events if e.kind == "buy"}
        ensure(bought.issubset(kept), "new purchase during deletion")
        point = trial.history[end]
        if not omitted:
            ensure(point == run.history[end], "empty omission changed path")
        out[field] = dict(key=key, contribution=dollars, removed=omitted, accepted=len(bought),
                          newly_failed=sorted(set(kept).difference(bought)),
                          checks=dict(trial.reviews), net=point.settled-PAR,
                          settled=point.settled, free=point.cash, marked=point.marked,
                          outstanding=point.open_units, queued=point.queued,
                          closed=sum(e.kind=="sell" and e.left==0 for e in trial.events))
    return out
