"""PIP-287. Independent portfolios and January stock diagnostics."""
import csv
import datetime as dt
import json
import itertools
import math
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from core import HOME, TEAMS, CHARGES, check, sha, verify_inputs, output, prices_and_roster, rank, signal_book, Ledger

YEARS = tuple(range(2016, 2027))


def artificial():
    # A missing middle date is disqualifying, even with both endpoints present.
    data = {"a": dict(A=1., B=1., C=1.), "b": dict(A=1., B=1.), "c": dict(A=2., B=2., C=100.)}
    check(rank(data, "ABC", "abc") == ["A", "B"], "eligibility or tie")
    data["d"] = dict(A=1., B=1.e9)
    check(rank(data, "ABC", "abc") == ["A", "B"], "future changed the signal")
    # A 50% reduction planned before a doubling sells half the new dollars.
    # B starts exactly at 50%. An order for C uses the third closing mark.
    sample = {
        "s": dict(A=1., B=1., C=1.),
        "t": dict(A=2., B=1., C=1.),
        "u": dict(A=2., B=1., C=1.),
        "v": dict(A=2., B=.5, C=1.),
        "w": dict(A=2., B=1., C=3.),
    }
    trial = Ledger("standard")
    trial.money = 0.
    trial.hold = {"A": 20000., "B": 20000.}
    trial.period("tuvw", sample, "s", {"A": .25, "B": .5, "C": .05})
    check(trial.trades[0] == ("t", "A", 20000., "sell"), "sale sized on execution date")
    buy_c = next(t for t in trial.trades if t[1] == "C")
    check(buy_c == ("w", "C", (50000.-11.)*.05, "buy"), "same-day sizing or delay")
    check(all(side == "sell" or date == "w" for date, _, _, side in trial.trades), "sale funded early")
    # Withdrawal of a holding quote at any time must block the run.
    broken = {k: v.copy() for k, v in sample.items()}
    broken["u"].pop("A")
    try:
        Ledger("stress").period("tuvw", broken, "s", {"A": 1.}, exit_all=True)
    except KeyError as err:
        check(err.args == ("A",), "wrong missing field")
    else:
        raise AssertionError("held price was silently replaced")
    light = Ledger("standard", 8.)
    light.period("tuvw", sample, "s", {"A": 1.}, exit_all=True)
    check(light.money == 8. and not light.trades, "minimum ignored")
    light = Ledger("standard")
    light.money, light.hold = 0., {"A": 20024.99, "B": 19975.01}
    check(not light.sell_plan({"A": .5, "B": .5}), "micro sale")
    light.hold = {"A": 20025., "B": 19975.}
    check(set(light.sell_plan({"A": .5, "B": .5})) == {"A"}, "exact minimum")
    return ["prior interior gap excluded", "alphabetical tie", "future ignored", "sale quantity fixed",
            "no buys before fourth close", "third close fixes dollars", "missing holding stopped",
            "eight dollars idle", "below minimum skipped", "minimum accepted"]


def selection(prices, names, groups):
    book = signal_book(prices, names, groups)
    sessions = list(itertools.chain.from_iterable(groups[13:-1]))
    complete = set(book["2016-01"][1])
    for d in sessions:
        complete.intersection_update(prices[d])
    strongest = sorted(complete, key=lambda s: (-prices[sessions[-1]][s]/prices[sessions[0]][s], s))[:3]
    excluded = {"all": set(), "no_named": {"NVDA", "GOOGL"}, "no_best": set(strongest)}
    signals = []
    plans = {key: {} for key in ("drift", "resize", "broad", "first", "qqq", "cash", "named",
                                 "drift_no_named", "resize_no_named", "drift_no_best", "resize_no_best")}
    eligibility = {}
    for year in YEARS:
        ym = f"{year}-01"
        dates, ordered = book[ym]
        check(dates[0][:7] == f"{year-2}-12" and dates[-1][:7] == f"{year-1}-12", "signal endpoints")
        for group, blocked in excluded.items():
            seq = [s for s in ordered if s not in blocked]
            eligibility[year, group] = seq
            leaders = seq[:5]
            signals.append(dict(year=year, group=group, eligible=len(seq), top="+".join(leaders),
                                base=dates[0], signal=dates[-1], prior_sessions=len(dates)))
            for prefix in ("drift", "resize"):
                strategy = prefix if group == "all" else prefix + "_" + group
                plans[strategy][year] = dict.fromkeys(leaders, .2)
        plans["broad"][year] = dict.fromkeys(ordered, 1./len(ordered))
        plans["first"][year] = plans["drift"][2016].copy()
        plans["qqq"][year] = {"QQQ": 1.}
        plans["cash"][year] = {}
        plans["named"][year] = {"NVDA": .5, "GOOGL": .5}
        check(all("SPY" not in plan[year] for plan in plans.values()), "SPY")
    return plans, signals, eligibility, strongest


def replay(prices, groups, key, plan, level, start, length, capital=40000.):
    ledger = Ledger(level, capital)
    for i in range(start, start+length):
        days = groups[13+i]
        year = int(days[0][:4])
        reselect = i == start or key.startswith("resize") or (i % 12 == 0 and (key.startswith("drift") or key == "broad"))
        weights = plan[year] if reselect else None
        ledger.period(days, prices, groups[12+i][-1], weights, exit_all=(i == start+length-1))
    return ledger


def trades_by_holding(ledger, key, plan):
    # Buy-in through final sale, inclusive. A continuing position may span successive selections.
    effects = []
    opened = {}
    for day, name, amount, side in ledger.trades:
        if name not in opened:
            check(side == "buy", "sale before buy")
            opened[name] = dict(first=day, gross=0., fees=0., tickets=0)
        pos = opened[name]
        pos["gross"] += amount if side == "sell" else -amount
        pos["fees"] += 1. + ledger.rate * amount
        pos["tickets"] += 1
        y = int(day[:4])
        sold = side == "sell" and (name not in plan[y] or day == "2026-06-30")
        if sold:
            pos = opened.pop(name)
            selected = [t for t in range(int(pos["first"][:4]), y+1) if name in plan[t]]
            check(selected and len(selected) == 1 + selected[-1]-selected[0], "interrupted selection")
            removal = "+".join(f"{t}:{name}" for t in selected)
            effects.append(dict(strategy=key, cost=ledger.level, ticker=name, last=day,
                                net=pos["gross"]-pos["fees"], removed=removal, **pos))
    check(not opened and len(effects) == ledger.account()["closures"] and
          abs(sum(e["net"] for e in effects) - ledger.money + ledger.start) < 1.e-5, "holding attribution")
    return effects


def prior_comparison(accounts):
    lookup = {(a["strategy"], a["cost"], a["start"], a["months"]): a for a in accounts}
    count = 0
    with (TEAMS / "stock_selection/sizing/Paths.csv").open(encoding="ascii") as fp:
        for row in csv.DictReader(fp):
            if row["key"] in ("qqq", "cash"):
                r = lookup[(row["key"], row["cost"], row["start"], int(row["months"]))]
                check(all(abs(r[c]-float(row[c])) < 1.e-5 for c in ("cash", "turnover", "fees")), "control cash")
                check(abs(r["drawdown"]-float(row["drawdown"])) < 1.e-8, "control risk")
                check(all(r[k] == int(row[k]) for k in ("sales", "buys", "closures")), "control counts")
                count += 1
    check(count == 2 * 2 * 116, "control total")
    return count


def january(prices, groups, eligibility):
    outcomes, counts = [], []
    for level in CHARGES:
        singles = {}
        for y in YEARS[:-1]:
            for name in eligibility[y, "all"]:
                trial = replay(prices, groups, "solo", {y: {name: 1.}}, level, 12*(y-2016), 12)
                row = trial.account()
                check(row["buys"] == row["sales"] == row["closures"] == 1, "stock turnover")
                singles[y, name] = row["cash"]
                outcomes.append(dict(year=y, cost=level, symbol=name, end_net=row["cash"]))
        for y in YEARS[:-1]:
            for group in ("all", "no_named", "no_best"):
                names = eligibility[y, group]
                leaders = names[:5]
                passed = [name for name in names if singles[y, name] >= 88000.]
                hits = [name for name in leaders if name in passed]
                repeats = [name for name in passed if singles.get((y+1, name), -1.) >= 88000.]
                counts.append(dict(year=y, cost=level, group=group, eligible=len(names),
                    losses=sum(singles[y, name] < 40000. for name in names), hits=len(passed),
                    top_hits=len(hits), top_losses=sum(singles[y, name]<40000. for name in leaders),
                    repeated=len(repeats) if y < 2025 else "", top_repeated=len(set(hits) & set(repeats)) if y < 2025 else "",
                    hit_names="+".join(passed), top_hit_names="+".join(hits), repeated_names="+".join(repeats)))
    return outcomes, counts


def score(seal):
    checks = artificial()
    prices, names, groups, coverage = prices_and_roster()
    plans, signals, eligibility, strongest = selection(prices, names, groups)
    runs = [(0, 126), (0, 60), (60, 66), (120, 6)] + [(j, n) for n in (12, 16) for j in range(127-n)]
    accounts, months, omissions, holdings, small = [], [], [], [], []
    for key, plan in plans.items():
        for level in CHARGES:
            micro = replay(prices, groups, key, plan, level, 0, 126, 8.)
            check(not micro.trades and micro.money == 8., "minimum check")
            small.append(dict(strategy=key, **micro.account()))
            for start, n in runs:
                ledger = replay(prices, groups, key, plan, level, start, n)
                accounts.append(dict(strategy=key, **ledger.account()))
                if n != 126:
                    continue
                months.extend(dict(strategy=key, cost=level, **r) for r in ledger.rows)
                if key not in ("drift", "resize"):
                    continue
                grouped = trades_by_holding(ledger, key, plan)
                holdings.extend(grouped)
                tests = [("slot", f"{year}:{ticker}") for year in YEARS for ticker in plan[year]]
                best = max(grouped, key=lambda x: x["net"])
                tests.append(("holding", best["removed"]))
                for kind, removed in tests:
                    reduced = {y: w.copy() for y, w in plan.items()}
                    for slot in removed.split("+"):
                        year, sym = slot.split(":")
                        check(reduced[int(year)].pop(sym) == .2, "incorrect slot")
                    trial = replay(prices, groups, key, reduced, level, 0, 126)
                    omissions.append(dict(strategy=key, kind=kind, removed=removed, **trial.account()))
        print("evaluated", key, flush=True)
    check(len(accounts) == 11*2*230 and len(months) == 11*2*126 and len(omissions) == 224, "scope")
    controls = prior_comparison(accounts)
    outcomes, freq = january(prices, groups, eligibility)
    sheets = dict(Accounts=accounts, Months=months, Signals=signals, Holdings=holdings, Omissions=omissions,
                  Pilot=small, January=outcomes, Frequency=freq)
    receipt = dict(protocol=seal, coverage=coverage, full_start=groups[13][0], full_end=groups[-2][-1],
                   sessions=sum(len(g) for g in groups[13:-1]), tests=checks, unpriced_held=0,
                   diagnostic_exclusion=strongest, prior_matched=controls, runtime=sys.version.split()[0],
                   rows={k: len(r) for k, r in sheets.items()},
                   sha256={k: output(k+".csv", r) for k, r in sheets.items()})
    print("verified", receipt["rows"], "receipt", output("Rebuilt.json", receipt))


def freeze():
    files = verify_inputs()
    return dict(files=files, own={s:sha(HOME/s) for s in ("Plan.md", "core.py", "replicate.py")})


if __name__ == "__main__":
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12),
          "requires Python 3.12 -B -I -S")
    if sys.argv[1:] == ["test"]:
        print(artificial())
    elif sys.argv[1:] == ["seal"]:
        check(not (HOME/"Seal.json").exists() and not (HOME/"Accounts.csv").exists(), "already sealed")
        print(output("Seal.json", dict(time=dt.datetime.now(dt.timezone.utc).isoformat(), files=freeze())))
    elif len(sys.argv) == 3 and sys.argv[1] == "score":
        check(sha(HOME/"Seal.json") == sys.argv[2] and
              json.loads((HOME/"Seal.json").read_bytes())["files"] == freeze(), "freeze changed")
        score(sys.argv[2])
    else:
        raise SystemExit("test, seal, or score with seal digest")
