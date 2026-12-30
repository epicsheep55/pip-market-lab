"""Offline PIP-178 selection challenge. No imports of another simulator."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal
from itertools import combinations
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
PLAN = ROOT.parent
INPUT = PLAN.parent.parent / "three_places"
NAMES = "ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP".split()
FIXED = ("BNB", "BTC", "ETH")
BASKETS = list(combinations(NAMES, 3))
MODES = ("Wait", "Once", "Hold")
RATES = {"standard": (20, 3100), "stress": (50, 6200)}
PERIODS = {"early": (date(2020, 1, 1), date(2023, 12, 31)),
           "later": (date(2024, 1, 1), date(2026, 11, 30))}
START, TICKET, CAP = 8_000_000, 620_000, 820_000
ORIGIN = date(2019, 11, 1)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def encoded(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + "\n").encode()


def read(path):
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def table(rows):
    s = io.StringIO(newline="")
    w = csv.DictWriter(s, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return s.getvalue().encode()


def price(x):
    value = Decimal(x) * 100_000_000
    assert value == int(value) > 0
    return int(value)


def raw_data():
    lock = json.loads((PLAN / "Freeze.json").read_bytes())
    for file, digest in lock["sha256"].items():
        assert sha(PLAN / file) == digest, file
    source = json.loads((INPUT / "Source.json").read_bytes())
    for file, digest in source["sources"].items():
        assert sha(INPUT / file) == digest == lock["sha256"]["../../three_places/" + file]
    assert source["price_rows"] == 31044 and source["calendar_days"] == 2587
    minimums = {}
    for info in json.loads((INPUT / "Reference.json").read_bytes())["market"]:
        ticker = info["symbol"].removesuffix("USDT")
        filters = [f for f in info["notional"] if f["filterType"] == "NOTIONAL" and f["applyMinToMarket"]]
        assert len(filters) == 1 and ticker not in minimums
        minimum = filters[0]["minNotional"]
        assert minimum == source["minimum"][info["symbol"]]
        assert Decimal(minimum) * 1_000_000 == int(Decimal(minimum) * 1_000_000)
        minimums[ticker] = int(Decimal(minimum) * 1_000_000)
    assert sorted(minimums) == NAMES
    bars = {}
    for name in NAMES:
        raw = read(INPUT / "prices" / f"{name}.csv")
        activity = read(INPUT / "support" / f"{name}.csv")
        assert len(raw) == len(activity) == 2587, f"Withhold missing {name} prices"
        bars[name] = []
        for i, (p, a) in enumerate(zip(raw, activity, strict=True)):
            expected = ORIGIN + timedelta(days=i)
            assert p["date"] == expected.isoformat()
            ms = (expected - date(1970, 1, 1)).days * 86_400_000
            assert int(a["open_ms"]) == ms and int(a["close_ms"]) == ms + 86_399_999
            assert Decimal(a["volume"]) > 0 and int(a["trades"]) > 0
            op, hi, low, cl = (price(p[k]) for k in ("open", "high", "low", "close"))
            assert low <= min(op, cl) <= max(op, cl) <= hi
            bars[name].append((op, low, cl))
        assert expected == date(2026, 11, 30)
    original = json.loads((INPUT / "Accounts.json").read_bytes())
    controls = {(r["window"], r["cost"], r["mode"]): r["net"] for r in original
                if not r["excluded"] and r["mode"] in ("Hold", "Keep", "Replace")}
    assert len(controls) == 12
    hold = [r for r in read(INPUT / "Sales.csv") if r["mode"] == "Hold" and not r["excluded"]]
    assert len(hold) == 12 and all(
        tuple(sorted(t["ticker"] for t in hold if t["window"] == w and t["cost"] == k)) == FIXED
        for w in PERIODS for k in RATES)
    return bars, minimums, controls, hold


def month_start(day, forward):
    month = day.year * 12 + day.month - 1 + forward
    return date(month // 12, month % 12 + 1, 1)


def calendar(window):
    start, finish = PERIODS[window]
    first = start + timedelta(days=(-start.weekday()) % 7)
    days = ((first + timedelta(days=i)) for i in range((finish - first).days + 1))
    return [(d, (d - ORIGIN).days) for d in days]


def economic(entry, sale100, rate, debit):
    # sale100 represents 100 times exit price in integer 1e-8 units, retaining
    # the exact 85% threshold even when the ordinary price lacks those ticks.
    num = TICKET * sale100
    den = 100 * entry
    gross = num // den
    credit = num * (10_000 - rate)**2 // (den * 10_000**2)
    net = credit - debit
    return gross, credit, net


def independent_name(name, bars, days, cost, mode):
    """Intended schedule before enforcing the shared budget, one name at a time."""
    rate, fixed = RATES[cost]
    debit = TICKET + 2 * fixed
    pending, bought = days[0][0], None
    rows = []
    for day, idx in days:
        op, low, cl = bars[name][idx]
        if not bought and day == pending:
            bought = day, op
        if bought is None:
            continue
        date_in, basis = bought
        if mode != "Hold" and low * 100 <= basis * 85:
            reason = "gap" if op * 100 <= basis * 85 else "stop"
            cash_price = min(op * 100, basis * 85)
        elif day == days[-1][0]:
            reason, cash_price = "end", cl * 100
        else:
            continue
        gross, credit, net = economic(basis, cash_price, rate, debit)
        rows.append(dict(ticker=name, entry=str(date_in), exit=str(day), reason=reason,
                         gross=gross - TICKET, credit=credit, net=net, costs=gross - TICKET - net))
        bought = None
        if mode != "Wait":
            break
        pending = month_start(day, 2)
    assert bought is None
    return rows


def ledger(names, bars, minimums, days, cost, mode):
    rate, fixed = RATES[cost]
    debit = TICKET + 2 * fixed
    settled = cash = START
    events, refusals = [], []
    active = {}
    due = {n: days[0][0] for n in names}
    lot_days = held_days = 0
    last = days[-1][0]

    def settle(name, price100, reason):
        nonlocal settled, cash
        when, basis = active.pop(name)
        gross, credit, net = economic(basis, price100, rate, debit)
        cash += credit
        settled += net
        assert cash + len(active) * debit == settled
        events.append(dict(ticker=name, entry=str(when), exit=str(day), reason=reason,
                           stake=TICKET, gross=gross - TICKET, net=net, cash=cash,
                           costs=gross - TICKET - net, fixed=2 * fixed, credit=credit, realized=settled,
                           sequence=len(events) + 1, elapsed=(day - when).days,
                           below_min_buy=int(TICKET < minimums[name]),
                           below_min_sale=int(gross < minimums[name])))
        if mode == "Wait" and reason != "end":
            due[name] = month_start(day, 2)

    for day, i in days:
        if mode != "Hold":
            for name in names:
                if name in active and bars[name][i][0] * 100 <= active[name][1] * 85:
                    settle(name, bars[name][i][0] * 100, "gap")
        if day == days[0][0] or day.day == 1:
            for name in names:
                if due.get(name) != day:
                    continue
                del due[name]
                assert name not in active
                if debit > min(CAP, cash, settled // 10):
                    refusals.append(dict(ticker=name, date=str(day), cash=cash, settled=settled,
                                         cash_short=int(cash < debit), cap_short=int(CAP < debit),
                                         tenth_short=int(settled // 10 < debit)))
                    if mode == "Wait":
                        due[name] = month_start(day, 1)
                    continue
                cash -= debit
                active[name] = day, bars[name][i][0]
                assert cash >= 0 and cash + len(active) * debit == settled
        lot_days += len(active)
        held_days += bool(active)
        if mode != "Hold":
            for name in names:
                if name in active and bars[name][i][1] * 100 <= active[name][1] * 85:
                    settle(name, active[name][1] * 85, "stop")
        if day == last:
            for name in names:
                if name in active:
                    settle(name, bars[name][i][2] * 100, "end")
    assert not active and cash == settled == START + sum(t["net"] for t in events)
    return events, refusals, lot_days, held_days


def summarize(names, events, refusals, lot_days, held_days, intended):
    net = sum(t["net"] for t in events)
    by_name = {k: sum(t["net"] for t in events if t["ticker"] == k) for k in names}
    best = max([0] + [t["net"] for t in events])
    best_name = max(by_name, key=by_name.get)
    intended_net = sum(sum(t["net"] for t in intended[n]) for n in names)
    actual = {(t["ticker"], t["entry"], t["exit"], t["reason"], t["net"]) for t in events}
    ideal = {(t["ticker"], t["entry"], t["exit"], t["reason"], t["net"]) for n in names for t in intended[n]}
    assert refusals or actual == ideal
    return dict(net=net, final=START+net, sales=len(events), costs=sum(t["costs"] for t in events),
                without_best=net-best, best=best, rejected=len(refusals),
                stops=sum(t["reason"] != "end" for t in events), lot_days=lot_days, held_days=held_days,
                largest_name=best_name, largest_contribution=by_name[best_name],
                weakest_deletion=net-by_name[best_name], intended_net=intended_net,
                budget_effect=net-intended_net, intended_sales=len(ideal),
                missing_intended=len(ideal-actual), new_from_delay=len(actual-ideal),
                below_buy=sum(t["below_min_buy"] for t in events), below_sale=sum(t["below_min_sale"] for t in events),
                overlap=len(set(names) & set(FIXED)), **{n: by_name.get(n, "") for n in NAMES})


def identity(t):
    return t["ticker"], t["entry"], t["exit"], t["reason"]


def subset_summary(rows):
    return dict(count=len(rows), median_final=median(r["final"] for r in rows),
                positive=sum(r["net"] > 0 for r in rows),
                ahead_of_fixed=sum(r["vs_fixed"] > 0 for r in rows),
                beats_hold=sum(r["vs_Hold"] > 0 for r in rows),
                beats_once=sum(r["vs_Once"] > 0 for r in rows),
                beats_keep=sum(r["vs_Keep"] > 0 for r in rows),
                positives_without_best=sum(r["without_best"] > 0 for r in rows),
                positives_after_all_name_omissions=sum(r["weakest_deletion"] > 0 for r in rows),
                reaches_100_sales=sum(r["sales"] >= 100 for r in rows))


def group_analysis(rows, sales, refused):
    fixed = next(r for r in rows if r["basket"] == "+".join(FIXED))
    rank = 1 + sum(r["net"] > fixed["net"] for r in rows)
    last_rank = sum(r["net"] >= fixed["net"] for r in rows)
    count = Counter(identity(t) for t in sales)
    names_per = Counter(n for b in BASKETS for n in b)
    assert set(names_per.values()) == {55} and max(count.values()) <= 55
    shared = Counter(count.values())
    return dict(fixed_rank_first=rank, fixed_rank_last=last_rank, fixed=fixed,
                intended_first_rank=1 + sum(r["intended_net"] > fixed["intended_net"] for r in rows),
                intended_last_rank=sum(r["intended_net"] >= fixed["intended_net"] for r in rows),
                broad=subset_summary(rows), overlap={str(n): subset_summary([r for r in rows if r["overlap"] == n])
                                                     for n in range(4)}, sales=len(sales), distinct_sales=len(count),
                repeated_sales=len(sales)-len(count), distinct_sold_only_once=shared[1],
                distinct_sold_in_all_55=shared[55], frequency=dict(sorted(shared.items())),
                unqualified_buys=sum(r["below_buy"] for r in rows),
                unqualified_gross_sales=sum(r["below_sale"] for r in rows),
                all_refusals=len(refused), refusals_cash=sum(t["cash_short"] for t in refused),
                refusals_cap=sum(t["cap_short"] for t in refused),
                refusals_tenth=sum(t["tenth_short"] for t in refused),
                refused_accounts=sum(r["rejected"] > 0 for r in rows),
                affected_sales=sum(r["missing_intended"] for r in rows),
                delayed_substitutes=sum(r["new_from_delay"] for r in rows),
                helped_by_limit=sum(r["budget_effect"] > 0 for r in rows),
                hurt_by_limit=sum(r["budget_effect"] < 0 for r in rows),
                turned_positive=sum(r["net"] > 0 >= r["intended_net"] for r in rows),
                lost_positive=sum(r["intended_net"] > 0 >= r["net"] for r in rows),
                max_sales=max(r["sales"] for r in rows),
                max_budget_effect=max(r["budget_effect"] for r in rows),
                min_budget_effect=min(r["budget_effect"] for r in rows))


def all_four(rows):
    return dict(positive=all(r["net"] > 0 for r in rows),
                without_best=all(r["without_best"] > 0 for r in rows),
                without_any_name=all(r["weakest_deletion"] > 0 for r in rows),
                beat_hold=all(r["vs_Hold"] > 0 for r in rows),
                beat_once=all(r["vs_Once"] > 0 for r in rows),
                beat_keep=all(r["vs_Keep"] > 0 for r in rows),
                beat_fixed=all(r["vs_fixed"] > 0 for r in rows),
                profitable_and_beats_controls=all(min(r["net"],r["vs_Hold"],r["vs_Once"],r["vs_Keep"])>0 for r in rows),
                positive_beating_controls_without_best=all(
                    min(r["net"],r["vs_Hold"],r["vs_Once"],r["vs_Keep"],r["without_best"])>0 for r in rows))


def run():
    bars, minimums, controls, old_hold = raw_data()
    ticks = {w: calendar(w) for w in PERIODS}
    assert [(s[0][0],s[-1][0]) for s in ticks.values()] == [
        (date(2020,1,6), date(2023,12,31)), (date(2024,1,1),date(2026,11,30))]
    assert month_start(date(2023,12,31), 2) == date(2024,2,1)
    assert month_start(date(2024,1,1), 2) == date(2024,3,1)
    assert month_start(date(2024,2,29), 2) == date(2024,4,1)
    assert economic(100, 8500, 20, 626_200)[2] == -101_306
    assert economic(100, 8500, 50, 632_400)[2] == -110_657
    accounts, intended_all, sales, refusals = [], [], [], []
    index = {}
    for window, days in ticks.items():
        for cost in RATES:
            for mode in MODES:
                header = dict(window=window, cost=cost, mode=mode)
                independent = {n: independent_name(n, bars, days, cost, mode) for n in NAMES}
                intended_all.extend(header | s for name in NAMES for s in independent[name])
                for names in BASKETS:
                    tag = header | dict(basket="+".join(names))
                    events, refused, lot_days, held_days = ledger(names,bars,minimums,days,cost,mode)
                    row = tag | summarize(names,events,refused,lot_days,held_days,independent)
                    if names == FIXED and mode == "Hold":
                        assert row["net"] == controls[window,cost,"Hold"]
                        old = [t for t in old_hold if t["window"] == window and t["cost"] == cost]
                        assert len(old) == len(events) == 3
                        for e, observed in zip(events,old,strict=True):
                            for k in ("ticker","entry","exit","net","costs","gross","realized","credit","cash"):
                                assert str(e[k]) == observed[k], (k,e[k],observed[k])
                    accounts.append(row)
                    index[window,cost,mode,names] = row
                    sales.extend(tag | t for t in events)
                    refusals.extend(tag | t for t in refused)
    for (window,cost,mode,names), row in index.items():
        for control in ("Hold","Once"):
            row[f"vs_{control}"] = row["net"] - index[window,cost,control,names]["net"]
        for control in ("Keep","Replace"):
            row[f"vs_{control}"] = row["net"] - controls[window,cost,control]
        row["vs_fixed"] = row["net"] - index[window,cost,mode,FIXED]["net"]
    assert len(accounts)==2640 and len(index)==2640
    pair_counts = Counter(len(set(a) & set(b)) for a,b in combinations(BASKETS,2))
    assert pair_counts == {0:9240,1:11880,2:2970}
    summary = dict(minimums=minimums, eligible_under_ticket=[n for n in NAMES if minimums[n] <= TICKET],
                   eligible_under_cap=[n for n in NAMES if minimums[n] <= CAP], hold_ledger_rows=len(old_hold),
                   basket_pairs_by_shared_names=dict(sorted(pair_counts.items())), rows=len(accounts),
                   underlying_rows=len(sales), distinct_sales_across_all_cases=len(set(map(identity,sales))),
                   counts_by_window_and_mode={}, scenarios={}, all_four={})
    assert not summary["eligible_under_ticket"] and not summary["eligible_under_cap"]
    distinct = []
    for window in PERIODS:
        for mode in MODES:
            def take(r):
                return r["window"] == window and r["mode"] == mode
            sub = [t for t in sales if take(t)]
            both = Counter(identity(t) for t in sub)
            keys = {k: Counter(identity(t) for t in sub if t["cost"] == k) for k in RATES}
            summary["counts_by_window_and_mode"][f"{window}_{mode}"] = dict(
                events=len(sub), distinct=len(both),
                common_costs=len(set(keys["standard"]) & set(keys["stress"])))
            for name,entry,exit_,reason in sorted(both):
                key = name,entry,exit_,reason
                distinct.append(dict(window=window, mode=mode, ticker=name, entry=entry, exit=exit_,reason=reason,
                                     standard=keys["standard"][key], stress=keys["stress"][key]))
            for cost in RATES:
                summary["scenarios"][f"{window}_{cost}_{mode}"] = group_analysis(
                    [r for r in accounts if take(r) and r["cost"]==cost],
                    [r for r in sub if r["cost"]==cost], [r for r in refusals if take(r) and r["cost"]==cost])
    survivors = []
    for mode in MODES:
        across = {}
        for names in BASKETS:
            cases = [index[w,c,mode,names] for w in PERIODS for c in RATES]
            across[names] = all_four(cases)
            survivors.append(dict(mode=mode,basket="+".join(names),overlap=len(set(names)&set(FIXED))) |
                             {k:int(v) for k,v in across[names].items()})
        summary["all_four"][mode] = {
            k:dict(count=sum(row[k] for row in across.values()),
                   by_overlap={str(n):sum(row[k] for b,row in across.items() if len(set(b)&set(FIXED))==n)
                               for n in range(4)},
                   by_name={name:sum(row[k] for b,row in across.items() if name in b) for name in NAMES})
            for k in across[FIXED]}
    files = {"Independent.csv":table(intended_all), "Cases.csv":table(accounts), "Events.csv":table(sales),
             "Shared.csv":table(distinct), "Across.csv":table(survivors), "Summary.json":encoded(summary)}
    if refusals:
        files["Refused.csv"] = table(refusals)
    return files


def main():
    assert sys.version_info[:2] == (3,12) and __debug__
    if sys.argv[1:] not in (["save"], ["check"]):
        raise SystemExit("Choose save or check.")
    method = json.loads((ROOT / "Method.json").read_bytes())
    for name, digest in method["sha256"].items():
        assert sha(ROOT/name) == digest, name
    results = run()
    hashes = {k:hashlib.sha256(v).hexdigest() for k,v in results.items()}
    receipt = ROOT / "Receipt.json"
    if sys.argv[1] == "save":
        assert not receipt.exists() and all(not (ROOT / name).exists() for name in results)
        for name, contents in results.items():
            (ROOT / name).write_bytes(contents)
        receipt.write_bytes(encoded(dict(task="PIP-178", utc=datetime.now(UTC).isoformat(),
            python=sys.version, source=sha(ROOT / "Method.json"), sha256=hashes)))
    else:
        reference = json.loads(receipt.read_bytes())
        assert reference["source"] == sha(ROOT / "Method.json") and reference["sha256"] == hashes
        assert all(sha(ROOT/k) == v for k,v in hashes.items())
    print(json.dumps(hashes,indent=2))


if __name__ == "__main__":
    main()
