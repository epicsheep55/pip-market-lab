"""Reconcile sealed independent ledgers with the primary CSVs without importing the study."""
from collections import Counter
import csv
from hashlib import sha256
from itertools import groupby
import json
from math import floor
from challenge import archive, check_original, investigate
from rebuild import (EDGES, FEES, HERE, SEAL, TEST, Market, bytestring, change, digest, immutable,
                     iso, need)


def matching(row, expected, key):
    need(row.keys() == expected.keys(), (key, row.keys() ^ expected.keys()))
    for field, v in expected.items():
        text = "" if v is None else str(v)
        need(row[field] == text, (key, field, row[field], text))


def key(row):
    return "|".join(row[k] for k in ("group", "window", "rule", "scenario", "omitted"))


def read(name):
    with (TEST / (name + ".csv")).open(encoding="utf-8", newline="") as f:
        yield from csv.DictReader(f)


def identity(k):
    return dict(zip(("group", "window", "rule", "scenario", "omitted"), k.split("|")))


def boundaries(group, window):
    edges = EDGES[group]
    if window == "matched":
        return "2025-02", "2026-08"
    if window == "full":
        return edges[0], edges[-1]
    i = ("explore", "validation", "later").index(window)
    return edges[i:i + 2]


def sales(m, k, tr, rec):
    case = identity(k)["scenario"]
    bp, fee = FEES[case]
    measured = Counter()
    events = []
    for row in tr:
        start = (int(row["entry"]) - m.epoch) // 3600
        end = (int(row["exit"]) - m.epoch) // 3600
        name = row["symbol"]
        op = m.series[name][0]
        ratio = op[end] / op[start]
        if row["reason"] == "stop":
            measured["worse_gaps"] += int(op[end] < .85 * op[start])
            ratio = min(.85, ratio)
        stake = int(row["stake"])
        pnl = change(stake, ratio, bp, fee, case)
        gross = floor(stake * ratio) - stake
        paid = stake + fee
        received = paid + pnl
        when = m.when(end)
        cash = int(row["cash"])
        expected = dict(**identity(k), symbol=name, decision=m.when(start-1), entry=m.when(start),
                        exit=when, reason=row["reason"], stake=stake, ratio=round(ratio, 12),
                        paid=paid, received=received, raw=gross, net=pnl, friction=gross-pnl, cash=cash)
        matching(row, expected, (k, when))
        events.append((m.when(start-1), name, m.when(start), when, row["reason"],
                       stake, round(ratio, 12), pnl, cash))
        measured.update(paid=paid, received=received, raw=gross, wins=int(pnl > 0))
    need(sha256(bytestring(events)).hexdigest() == rec["trades_hash"], k)
    return events, measured


def account(m, k, rec, events, totals):
    identity_fields = identity(k)
    lhs, rhs = boundaries(identity_fields["group"], identity_fields["window"])
    omitted = identity_fields["omitted"]
    start = m.index(lhs)
    counts, net = Counter(rec["counts"]), rec["terminal"]
    missing = thin = 0
    for hour in range(start, start + 6 * counts["reviews"], 6):
        available = len(m.features[hour].keys() - {omitted})
        missing += 7 - bool(omitted) - available
        thin += int(available < 4)
    info = dict(**identity_fields, start=lhs, end=rhs, sales=rec["sales"], symbols=rec["symbols"],
                disjoint=rec["disjoint"], net=net, closed_net=rec["closed"], cash=rec["available"],
                draw=rec["draw"], friction=rec["friction"], missing_histories=missing,
                no_quorum=thin, no_pick=counts["reviews"]-counts["signals"]-thin,
                busy=counts["overlap"], too_late=counts["window_end"], reviews=counts["reviews"],
                blocked=counts["blocked"], too_small=counts["too_small"], releases=counts["resets"],
                missed_entry=counts["no_entry"], stops=counts["stop"])
    for name in ("wins", "paid", "received", "raw", "worse_gaps"):
        info[name] = totals[name]
    u = rec["unknown"] or [None] * 5
    info.update(open_symbol=u[1], open_entry=u[2], unpriced_at=u[3], open_stake=u[4])
    for category, keyfn in (("sale", lambda x: str(x[3])), ("month", lambda x: iso(x[3])[:7]),
                            ("asset", lambda x: x[1])):
        contributions = Counter()
        for e in events:
            contributions[keyfn(e)] += e[7]
        summary = rec["concentration"][category]
        high, pool = summary["best"], summary["positive"]
        info[category + "_name"] = max((s for s, y in contributions.items() if y == high and y > 0), default="")
        info[category + "_amount"] = high
        info[category + "_positive"] = pool
        info[category + "_share_positive"] = round(high/pool, 9) if pool else None
        info[category + "_share_net"] = round(high/net, 9) if net and net > 0 else None
        info["without_" + category] = summary["without"] if net is not None else None
    return info


def passive(runs):
    todo = {}
    for k, r in runs.items():
        if "benchmarks" not in r:
            continue
        tag = identity(k)
        for item in r["benchmarks"] + [r["hold_first"]]:
            label = "first" if item is r["hold_first"] else "single"
            index = tag["group"], tag["window"], tag["scenario"], label, item["symbol"]
            # The first purchase is made from untouched cash, so all such stakes equal the cap.
            need(item["net"] is not None)
            todo[index] = dict(zip(("group", "window", "scenario", "reference", "symbol"), index))
            todo[index].update(entry=item["start"], exit=item["end"], stake=620000, entry_missing=0,
                               exit_missing=0, intermediate_missing=item["gaps"], net=item["net"])
    count = len(todo)
    for row in read("passive"):
        i = tuple(row[x] for x in ("group", "window", "scenario", "reference", "symbol"))
        matching(row, todo.pop(i), i)
    need(not todo)
    return count


def comparisons(runs):
    todo = {(g, w) for g in EDGES for w in ("full","matched","explore","validation","later")}
    result = {}
    for row in read("comparisons"):
        g, w = row["group"], row["window"]
        todo.remove((g, w))
        x = investigate(runs, g, w)
        n, f = x["net"], x["fixed_net"]
        values = list(x["omitted"].values())
        worst = min(values) if None not in values else None
        info = dict(group=g, window=w, net=n, sales=x["sales"], fixed_net=f, fixed_sales=x["fixed_sales"],
                    momentum_net=x["momentum"], hold_sol=x["SOL"], mean_hold=x["mean"],
                    first_hold=x["candidate_first_hold"], stress_net=x["stress"], sale15_net=x["adverse"],
                    gross_change=x["price_effect_difference"], friction_saved=x["friction_saved"],
                    worst_exclusion=worst, unpriced_exclusions=values.count(None),
                    positive_exclusions=sum(v is not None and v > 0 for v in values))
        def wins(a, b=0):
            return None if a is None or b is None else a > b
        checks = dict(fewer_sales=info["fixed_sales"] > info["sales"], lower_friction=wins(x["friction_saved"]),
                      at_least_100=x["sales"] >= 100, beat_cash=wins(n), beat_fixed=wins(n, f),
                      beat_momentum=wins(n, x["momentum"]), beat_sol=wins(n, x["SOL"]),
                      beat_mean=wins(n, x["mean"]), beat_first=wins(n, x["candidate_first_hold"]),
                      stress_positive=wins(x["stress"]), sale15_positive=wins(x["adverse"]),
                      drop_best_sale=wins(x["arithmetic"]["sale"]), drop_best_asset=wins(x["arithmetic"]["asset"]),
                      drop_best_month=wins(x["arithmetic"]["month"]), exclusions_positive=wins(worst))
        if n is None or f is None:
            checks["fewer_sales"] = None
        info.update(checks)
        info.update(failures="|".join(a for a, v in checks.items() if v is False),
                    undefined="|".join(a for a, v in checks.items() if v is None), passes=all(checks.values()),
                    original_gate=x["all_true"] if w in ("validation","later") else None)
        matching(row, info, (g, w))
        result[g + "|" + w] = dict(fail=sum(v is False for v in checks.values()),
                                   unknown=sum(v is None for v in checks.values()), passed=info["passes"])
    need(not todo)
    return result


def main():
    runs = archive()
    proof = json.loads((TEST / "receipt.json").read_bytes())["sealed"]
    need(proof["source_seal"] == digest(TEST / "code.json"))
    seal = json.loads((TEST / "code.json").read_bytes())["sealed"]
    need(seal == {"plan": SEAL, "score": digest(TEST / "score.py")})
    for name, file in proof["files"].items():
        need(digest(TEST / name) == file["sha256"], name)
    cases = {}
    for row in read("cases"):
        k = key(row)
        need(k not in cases)
        cases[k] = row
    need(cases.keys() == runs.keys())
    sale_count = 0
    current_group = None
    m = None
    for k, rows in groupby(read("trades"), key=key):
        group = identity(k)["group"]
        if current_group != group:
            current_group = group
            m = None
            m = Market(group)
        e, metrics = sales(m, k, rows, runs[k])
        matching(cases.pop(k), account(m, k, runs[k], e, metrics), k)
        sale_count += len(e)
    need(not cases, "unmatched account")
    comp = comparisons(runs)
    counts = {"trades.csv": sale_count, "cases.csv": len(runs), "passive.csv": passive(runs),
              "comparisons.csv": len(comp)}
    need(counts == {k: v["rows"] for k, v in proof["files"].items()})
    internal = ("independent.json", "rebuild.py", "checks.json", "edges.py", "challenge.py",
                "challenge.json", "compare.py")
    out = dict(primary=digest(TEST / "receipt.json"), evidence={s: digest(HERE / s) for s in internal},
               field_matches=counts, controls=check_original(runs), comparisons=comp,
               unresolved_accounts=sum(v["unknown"] is not None for v in runs.values()))
    immutable("receipt.json", (json.dumps(out, indent=2, sort_keys=True) + "\n").encode())
    print("All fields reconciled", counts, "Unresolved", out["unresolved_accounts"])


if __name__ == "__main__":
    main()
