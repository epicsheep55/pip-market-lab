"""Generate the fixed allocation grid locally. No external activity."""
import argparse
from collections import Counter
import csv
from dataclasses import asdict
from io import StringIO
import json

from policies import (Account, COSTS, CROSSINGS, LEVELS, MODES, ORDERS, PLAN, PRICE,
                      ROOT, RULES, STARTS, TAPE, U, ceiling, digest, limit, offer,
                      paths, replay, require)


def table(data, integers=()):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=data[0].keys(), lineterminator="\n")
    writer.writeheader()
    for r in data:
        writer.writerow({k: f"{v/U:.6f}" if type(v) is int and k not in integers else v
                         for k, v in r.items()})
    return out.getvalue().encode()


def encode(value):
    return (json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":"))+"\n").encode()


def levels():
    rows = []
    s = COSTS["base"]
    for level in LEVELS:
        h = level*U
        for name in RULES:
            g = limit(name, h)
            core = h-g
            buy = offer("artificial", 0, 100*PRICE, g, s)
            gross = buy.gross(50*PRICE) if buy else None
            resolved = bool(buy and gross >= 5*U)
            mark = buy.mark(50*PRICE, s) if buy else 0
            value = h-buy.debit+mark if buy else h
            cap = ceiling(h,g)
            rows.append(dict(high=h, policy=name, growth=g, growth_pct=round(100*g/h, 8),
                             locked=core, surplus=h-g-core, after_total_growth_loss=core,
                             full_loss_account_halt=core*10 <= 7*h,
                             strict_cap=cap, strict_permitted=bool(offer("test", 0, 100*PRICE, cap, s)),
                             buy_possible=bool(buy), gap_gross=gross, sale_possible=resolved,
                             entry_cost=buy.fee if buy else None, exit_cost=s.fee(gross) if resolved else None,
                             gap_mark_total=value, gap_loss_pct=round(100*(h-value)/h, 8),
                             gap_cash_after_sale=value if resolved else None,
                             growth_after_sale=value-core if resolved else None,
                             new_buy_after_sale_possible=bool(offer("test", 2, 100*PRICE,
                                                         value-core, s)) if resolved else None))
    return rows


def crossings():
    rows = []
    for policy in RULES:
        book = Account(policy, CROSSINGS[0]*U)
        for i, value in enumerate(CROSSINGS):
            swept = book.settle(value*U)
            rows.append(dict(policy=policy, point=i, total=value*U, high=book.h,
                             locked=book.locked, transferred=swept, available=book.ready()))
    return rows


def build():
    series = paths()
    data, samples = [], {}
    for path, tape in series.items():
        for start in STARTS:
            for mode in MODES:
                for cost in COSTS:
                    for rule in RULES:
                        trace = [] if start == 8 and cost == "base" and mode != "existing_cap" else None
                        result = replay(rule, start*U, tape, cost, mode, trace)
                        row = dict(path=path, **result)
                        data.append(row)
                        if trace is not None:
                            samples["/".join((path, mode, rule))] = trace
    require(len(data) == 2560 and len({(r["path"],r["start"],r["cost"],r["mode"],
                                        r["policy"]) for r in data}) == 2560, "missing scenario")
    blocked = [r for r in data if r["mode"] == "existing_cap"]
    require(all(r["cash"] == r["start"] and not r["completed"] and
                r["denied"] == r["opportunities"] for r in blocked), "cap mismatch")
    for r in data:
        if (r["path"],r["policy"],r["mode"],r["start"],r["cost"]) == (
                "full","no_split","minimums",8*U,"base"):
            require(r["cash"] == 16_851_414 and r["completed"] == 82, "unsplit control mismatch")
    checkpoints = levels()
    fixture = crossings()
    metadata = dict(
        units="integer micro-USDT, quantity and prices 1e8, timestamps UTC",
        sources={"Protocol.md":PLAN, "../core/trace.json":TAPE, "../core/ledger.py":ORDERS,
                 "policies.py":digest(ROOT/"policies.py"), "compare.py":digest(ROOT/"compare.py")},
        source_row="events[8/unsplit]", pairs={k:[asdict(v) for v in tape] for k,tape in series.items()},
        costs={k:asdict(v) for k,v in COSTS.items()},
        rows=data, checkpoints=checkpoints, repeated_settlements=fixture,
        traces_8_base=samples, states=dict(Counter(x["status"] for x in data)))
    counters = ("opportunities","observed","completed","denied","sweep_count")
    return {"proof.json": encode(metadata), "grid.csv": table(data,counters),
            "levels.csv": table(checkpoints), "crossings.csv": table(fixture, ("point",)),
            "base.csv": table([v for v in data if v["start"] == 8*U and
                              v["path"] == "full" and v["cost"] == "base"], counters)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    check = parser.parse_args().check
    for name, content in build().items():
        path = ROOT/name
        if check:
            require(path.read_bytes() == content, name + " differs")
        else:
            path.write_bytes(content)
        print("PASS", name, len(content))

