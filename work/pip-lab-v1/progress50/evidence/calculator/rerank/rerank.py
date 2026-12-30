"""Independent omission test. Reads archival prices and the original fixed filters only."""
import hashlib
import json
import math
import runpy
import sys
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
from statistics import fmean

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import calculate as c
from transfer import verify as sources
from calculate import require, digest

NAMES = ("original", "robustness/omit_jump", "costs/impulse")
P50 = HERE.parents[2]
FREEZE = {
    HERE / "Scope.md": "4245c87918b7846e3604cffaee71c27af35c15693c787d3c00f10060c80c501d",
    HERE.parent / "calculate.py": "d38533c0a0f9205b54d2cee8368db5e5f59d42d728678cb1c36a5f2158bf2e68",
    HERE.parent / "transfer/verify.py": "f60ca6b7646e098a8d6f5dad47230f8b8cf6acd142d8400f0f29c457b1b79874",
    P50 / NAMES[1] / "rule.py": "c2c2f0bc76b419d8a067d871c3f910dc2e0a8b23c3f1728c626a50a72fc7e963",
    P50 / NAMES[2] / "rule.py": "546e1d07446fe2c6a63283e139c2bc27ad552f9b081cbfc075d21d31e955695a",
}


def choose(history):
    require(len(history) == 6 and tuple(history) == tuple(sorted(history)), "six tickers in order")
    rising = [(p[-1] / p[-25] - 1, symbol) for symbol, p in history.items() if p[-1] > p[-25]]
    if len(rising) >= 4:
        qualified = [(r, s) for r, s in rising if history[s][-1] > history[s][-7]]
        return max(qualified, key=lambda t: t[0])[1] if qualified else None
    if len(rising) == 3:
        return None
    lows = []
    for s, values in history.items():
        recent = values[-24:]
        avg = fmean(recent)
        sd = math.sqrt(fmean((p - avg) ** 2 for p in recent))
        if sd:
            z = (values[-1] - avg) / sd
            if z < -1.75:
                diffs = [b - a for a, b in zip(values[-15:-1], values[-14:], strict=True)]
                norm = sum(map(abs, diffs))
                if norm > 0 and sum(x for x in diffs if x > 0) / norm < .4:
                    lows.append((z, s))
    return min(lows)[1] if lows else None


def nominate(six, end, filters):
    picks = {n: [] for n in NAMES}
    for h in range(168, end, 6):
        history = {s: closes[h - 168:h] for s, closes in six.items()}
        symbol = choose(history)
        picks[NAMES[0]].append(symbol or "")
        for name, apply in filters.items():
            chosen = apply(history, symbol)
            require(chosen is None or chosen == symbol, "replacement forbidden")
            picks[name].append(chosen or "")
    return picks


def account(period, omitted, name, fee, picks, end, rules, tapes, passive):
    sales, skipped = c.settle(picks, 168, end, rules, tapes, D(fee) / 1000000)
    require(not skipped["unresolved"] and not skipped["missing_entry"], "unresolved or missing price")
    require(len(sales) + sum(skipped.values()) == len(picks), "review count")
    cash = peak = D(8)
    drop = best = D(0)
    by_asset, counts = Counter(), Counter()
    exit_hour = -1
    for t in sales:
        require(t.symbol != omitted and exit_hour < t.decision < t.entry <= t.exit < end, "date or asset")
        require(picks[(t.decision - 168) // 6] == t.symbol, "ticker substitution")
        exit_hour = t.exit
        cash += t.credit - t.debit
        require(cash == t.settled, "cash reconciliation")
        peak = max(cash, peak)
        drop = max(drop, peak - cash)
        best = max(best, t.net)
        by_asset[t.symbol] += t.net
        counts[t.symbol] += 1
    winner = max((s for s in sorted(by_asset) if by_asset[s] > 0), key=by_asset.get, default="")
    row = dict(period=period, omitted=omitted, rule=name, micro=fee, sales=len(sales), cash=cash,
               no_best=cash - best, no_asset=cash - by_asset[winner], drawdown=drop,
               positive=sum(t.net > 0 for t in sales), stops=sum(t.reason == "stop" for t in sales),
               passive=passive, unresolved=skipped["unresolved"], missing_entry=skipped["missing_entry"],
               reviews=len(picks), nominations=sum(bool(s) for s in picks),
               best_sale=best, best_asset=winner, asset_gain=by_asset[winner],
               repeats=len(sales) - len(counts), fixed_paid=2 * D(fee) * len(sales) / 1000000,
               nominations_sha256=hashlib.sha256(",".join(picks).encode()).hexdigest())
    for s in c.TICKERS:
        row[s + "_sales"] = counts[s]
        row[s + "_net"] = by_asset[s]
    return row


def replay(period, tapes, rules, end, filters):
    closes = {s: tuple(float(tapes[s][h].close) for h in range(end)) for s in c.TICKERS}
    passive = {}
    for fee in (0, 200):
        hold, skips = c.settle(["SOL"], 168, end, rules, tapes, D(fee) / 1000000, passive=True)
        require(len(hold) == 1 and not skips and hold[0].exit == end - 1, "passive control")
        passive[fee] = hold[0].settled
    for omitted in c.TICKERS:
        six = {s: values for s, values in closes.items() if s != omitted}
        restricted_tape = {s: tapes[s] for s in six}
        restricted_rules = {s: rules[s] for s in six}
        seq = nominate(six, end, filters)
        for name, picks in seq.items():
            require(omitted not in picks and len(picks) == (end - 168) // 6, "omission failure")
            for fee in (0, 200):
                yield account(period, omitted, name, fee, picks, end, restricted_rules,
                              restricted_tape, passive[fee])


def main():
    require(sys.version_info[:2] == (3, 12), "use Python 3.12")
    for path, expected in FREEZE.items():
        require(digest(path) == expected, "changed file " + str(path.name))
    filters = {n: runpy.run_path(str(P50 / n / "rule.py"))["choose"] for n in NAMES[1:]}
    rules, a, _ = c.inputs()
    b = sources.archive()
    rows = list(replay("full", a, rules, c.END, filters))
    rows.extend(replay("early", b, rules, sources.SPLIT, filters))
    require(len(rows) == 84, "case count")
    c.export(HERE / "Accounts.csv", rows)
    receipt = dict(accounts=len(rows), schedules=len(set((r["period"], r["omitted"], r["rule"]) for r in rows)),
                   six_symbol_reviews=(2056 + 1528) * 7, omitted_trades=sum(r[r["omitted"] + "_sales"] for r in rows),
                   missing_entries=sum(r["missing_entry"] for r in rows),
                   unresolved=sum(r["unresolved"] for r in rows),
                   account_sha256=digest(HERE / "Accounts.csv"), code_sha256=digest(Path(__file__)),
                   input_digests={p.relative_to(P50).as_posix(): h for p, h in FREEZE.items()})
    (HERE / "Checks.json").write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2))


if __name__ == "__main__":
    main()
