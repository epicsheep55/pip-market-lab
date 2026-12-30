"""SOL-M1. Offline price-only falsification under the frozen Plan.md."""
from datetime import UTC, datetime
from decimal import Decimal as D, localcontext
import csv
import gzip
import hashlib
import json
from pathlib import Path


BASE = Path(__file__).resolve().parents[1]
START = int(datetime(2024,10,1,tzinfo=UTC).timestamp())
LAST = int(datetime(2026,11,30,23,tzinfo=UTC).timestamp())
M = D(1_000_000)
L = D(1_000_000_000)
NATIVE = 10_000_000
PRINCIPAL = 400_000
CASES = (("favorable",0,0),("illustrative",50,21_000),("stress",150,50_000))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def show(value):
    return format(value, "f").rstrip("0").rstrip(".") if "." in format(value,"f") else str(value)


def stamp(t):
    return datetime.fromtimestamp(t,UTC).strftime("%Y-%m-%dT%H:%MZ")


def inputs():
    freeze = BASE/"Freeze.json"
    assert digest(freeze) == "8e138b779f15f9fa49d036740aa29cfca97b7d0c748178a29330be21780e674a"
    for name,h in json.loads(freeze.read_bytes()).items():
        assert digest(BASE/name) == h, name
    teams = BASE.parents[3]/"teams"
    data = teams/"tape/output/SOLUSDC.csv.gz"
    preflight = json.loads((teams/"sol_feasibility/Capacity.json").read_bytes())
    audit = json.loads((teams/"tape/audit/report.json").read_bytes())
    assert digest(data) == preflight["sha256"] == audit["symbols"]["SOLUSDC"]["sha256_gzip"]
    assert audit["status"] == "passed" and audit["symbols"]["SOLUSDC"]["hourly_rows_matched"] == 19560
    assert preflight["first_opening_upper_bound_by_grid_hours"]["6"]["first_utc"]=="2026-12-05T00:00:00+00:00"
    bars = {}
    with gzip.open(data,"rt",encoding="ascii",newline="") as f:
        rd = csv.DictReader(f)
        assert rd.fieldnames == list("tohlcqnb")
        for t in range(START, LAST+1, 3600):
            r = next(rd)
            assert int(r["t"]) == t
            o = D(r["o"])
            assert o.is_finite() and o > 0
            if t == LAST:
                bars[t] = (o,None,None)
                break
            h,l,c,q,b = (D(r[k]) for k in "hlcqb")
            assert 0 < l <= min(o,c) <= max(o,c) <= h
            assert q>0 and int(r["n"]) > 0 and 0<=b<=q
            bars[t] = (o,l,c)
    assert len(bars)==(LAST-START)//3600+1
    return bars


def reviews(bars, initial_usdc):
    anchors = [t for t in bars if stamp(t).endswith("-01T00:00Z")]
    events = {}
    for month_start, decision in zip(anchors,anchors[1:]):
        prior_open, prior_close = bars[month_start][0], bars[decision-3600][2]
        ceiling = min(D(".8"),(initial_usdc/M+prior_close*NATIVE/L)/10)
        reserved = D(".4")+D(".00505")*prior_close
        events[decision] = dict(decision=stamp(decision), prior_open=show(prior_open),
                                prior_close=show(prior_close), up=prior_close>prior_open,
                                ceiling=show(ceiling), required=show(reserved),
                                shortfall=show(reserved-ceiling), reserve_pass=reserved<=ceiling)
    assert len(events)==25 and not any(r["reserve_pass"] for r in events.values())
    return events


def exercise(bars, signals, cash, bps, fee):
    initial = cash
    lamports = NATIVE
    keep = 1-D(bps)/10000
    journal, actions = [], []
    held = pending = None
    for t,(raw_open,_,_) in bars.items():
        stop = held is not None and bars[t-3600][1] <= held["trigger"]
        if stop or (held is not None and (pending=="sell" or t==LAST)):
            proxy = min(raw_open, held["trigger"]) if stop else raw_open
            proceeds = int(held["units"]*proxy*keep/1000)
            cost = fee*(held["price"]+raw_open)/L
            gain = (proceeds-PRINCIPAL)/M-cost
            cash += proceeds
            lamports -= fee
            assert lamports>=0 and proceeds>0
            journal.append(dict(entry=stamp(held["time"]), exit=stamp(t),
                hours=(t-held["time"])//3600, reason="stop" if stop else ("terminal" if t==LAST else "month"),
                raw_entry=show(held["price"]), raw_exit=show(raw_open),
                proxy_exit=show(proxy), bought_lamports=held["units"],
                debit_micro=PRINCIPAL, credit_micro=proceeds,
                native_cost_usd=show(cost), event_net_usd=show(gain),
                remaining_usdc_micro=cash, remaining_native_lamports=lamports))
            held = None
        elif pending=="buy":
            assert held is None and t<LAST and not stop
            cap = min(D(".8"),(cash/M+lamports*raw_open/L)/10)
            if (cash<PRINCIPAL or lamports<max(1_200_000,2*fee)
                    or PRINCIPAL/M+fee*raw_open/L>cap):
                actions[-1]["action"]="capacity_refused"
            else:
                qty = int(PRINCIPAL*1000*keep/raw_open)
                assert qty>0
                held = dict(units=qty, price=raw_open, time=t, trigger=raw_open*D(".85"))
                cash -= PRINCIPAL
                lamports -= fee
        pending = None
        if t in signals:
            up = signals[t]["up"]
            if stop:
                action = "stop_priority"
            elif held is None:
                action = "buy" if up else "stay_flat"
            else:
                action = "retain" if up else "sell"
            if action in ("buy","sell"):
                pending = action
            actions.append(dict(decision=stamp(t), action=action))
    assert held is None and pending is None and len(actions)==len(signals)
    mark = bars[LAST][0]
    retained = initial/M+NATIVE*mark/L
    terminal = cash/M+lamports*mark/L
    gains = [D(e["event_net_usd"]) for e in journal]
    costs = sum((D(e["native_cost_usd"]) for e in journal),D(0))
    net = sum(gains,D(0))
    best = max([D(0),*gains])
    assert cash-initial == sum(e["credit_micro"]-e["debit_micro"] for e in journal)
    assert net+costs == (cash-initial)/M and lamports==NATIVE-2*fee*len(journal)
    assert terminal-retained==(cash-initial)/M-(NATIVE-lamports)*mark/L
    totals = dict(bps_per_leg=bps,fee_lamports_per_leg=fee,closed=len(journal),
                  stops=sum(e["reason"]=="stop" for e in journal),
                  retained_reviews=sum(a["action"]=="retain" for a in actions),
                  cash_refusals=sum(a["action"]=="capacity_refused" for a in actions),
                  exposure_hours=sum(e["hours"] for e in journal),
                  profitable=sum(g>0 for g in gains), principal_turnover_micro=PRINCIPAL*len(journal),
                  native_spent=NATIVE-lamports, native_cost_usd=show(costs),
                  usdc_change=show((cash-initial)/M), event_net_usd=show(net),
                  best_event_usd=show(best), no_best_usd=show(net-best),
                  best_exit=journal[gains.index(best)]["exit"] if best>0 else None,
                  usdc_micro=cash, native_lamports=lamports, terminal_usd=show(terminal),
                  excess_unchanged=show(terminal-retained), excess_cash=show(terminal-8),
                  missing_marks=0, unresolved=0)
    return dict(totals=totals, actions=actions, events=journal)


def measure():
    with localcontext() as context:
        context.prec = 80
        bars = inputs()
        start, mark = bars[START][0], bars[LAST][0]
        initial = int((8-NATIVE*start/L)*M)
        assert initial==6_474_900 and initial/M+NATIVE*start/L==8
        targets = reviews(bars,initial)
        controls = dict(start=stamp(START),end=stamp(LAST),elapsed_hours=(LAST-START)//3600,
            start_open=show(start),final_open=show(mark),all_cash_usdc_micro=8_000_000,
            unchanged_usdc_micro=initial,unchanged_native_lamports=NATIVE,
            unchanged_terminal_usd=show(initial/M+NATIVE*mark/L),
            up_reviews=sum(r["up"] for r in targets.values()),
            closest_reserve_shortfall_usd=show(min(D(r["shortfall"]) for r in targets.values())),
            monthly_reserve_passes=0,eligible_sales=0,verified_routes=0,unseen_hours=0)
        cases = {key:exercise(bars,targets,initial,bps,fee) for key,bps,fee in CASES}
        stress = cases["stress"]["totals"]
        return dict(label="SOL-M1", archive_reused=True, controls=controls,
            calendar=list(targets.values()), hypothetical=cases,
            passes_price_test=all(D(stress[k])>0 for k in (
                "event_net_usd","no_best_usd","excess_unchanged","excess_cash")),
            market_credit=0)
