"""Read only pinned monthly outputs. Python 3.12 -B -I -S. Writes to this folder only."""
from collections import defaultdict
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import csv
import io
import json
import sys

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "pulse33"
PINS = {
    "ideas/critic/Check.json": "b205cfd98b6709edf50c44d517828c8541013b929464d47eff94010415a0e403",
    "ideas/Result.json": "a4b2cfc48ad924207c478e8a4d752f185b3ee3d5d8164fa794457ae119f9c5c1",
    "robustness/Months.csv": "6a2fe5361a1a1ef39f95a0e78471e09fe68c2f4ff43ad5a6295eaef556624d71",
    "robustness/Result.json": "db370e3aca09244930ee95b479200c672df440eedc2bd28b6eefbe80e0a180af",
}
INITIAL = D("40000")


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def read(name):
    data = (SOURCE / name).read_bytes()
    check(sha256(data).hexdigest() == PINS[name], name)
    if name.endswith(".json"):
        return json.loads(data, parse_float=D)
    return csv.DictReader(io.StringIO(data.decode("ascii")))


def money(number):
    return format(number, ".2f")


def series(start, n, rows, first, terminal):
    check(len(rows) == n, "coverage")
    prev = INITIAL
    for i, (month, end, change, _) in enumerate(rows):
        check(month == f"{start+i//12}-{i%12+1:02d}", "month gap or duplicate")
        check(end.is_finite() and end >= 0, "invalid value")
        if change is not None:
            check(abs(end-prev-change) <= D("0.000000000002"), "broken monthly balance")
        prev = end
    check(abs(rows[11][1]-INITIAL-D(first)) <= D(".005"), "year one mismatch")
    check(abs(rows[-1][1]-D(terminal)) <= D(".005") and rows[-1][3] == "cash", "close mismatch")
    return rows


def collect():
    paths, blocked = {}, []
    stock = read("ideas/Result.json")
    check(stock["source"]["missing_required_closes"] == 0, "missing stock observations")
    for case in read("ideas/critic/Check.json")["cases"]:
        if case["capital"] != INITIAL:
            continue
        span, fee, rule = case["period"], case["cost"], case["rule"]
        tag = fee if span == "full" else fee+"_"+span
        summary = stock["accounts"]["40000"][tag][rule]
        key = ("stock", span, rule, fee)
        check(key not in paths, "duplicate stock case")
        start, n = {"full": (2016, 126), "early": (2016, 60), "late": (2021, 66)}[span]
        rows = [(m["month"], D(m["closing"]), None,
                 "cash" if i == n-1 or rule == "cash" else "mark")
                for i, m in enumerate(case["monthly"])]
        paths[key] = series(start, n, rows, summary["first_12_net"], summary["cash"])
    check(len(paths) == 16, "stock count")
    crypto = read("robustness/Result.json")
    check(crypto["coverage"]["missing_sessions"] == 0, "missing crypto sessions")
    ledger = defaultdict(list)
    for m in read("robustness/Months.csv"):
        if D(m["budget_usd"]) == INITIAL:
            key = ("crypto", m["span"], m["strategy"], m["cost"])
            state = "mark" if int(m["open_positions"]) else "cash"
            if state == "cash":
                check(m["cash_usd"] == m["liquidation_usd"], "cash reconciliation")
            ledger[key].append((m["month"], D(m["liquidation_usd"]), D(m["change_usd"]), state))
    for case in crypto["cases"]:
        if D(case["budget_usd"]) != INITIAL:
            continue
        key = ("crypto", case["span"], case["strategy"], case["cost"])
        check(key not in paths, "duplicate crypto case")
        if case["status"] == "withheld":
            check(key not in ledger and case["first12_net_usd"] is None, "imputed missing case")
            blocked.append({k: case[k] for k in ("span", "strategy", "cost", "completed_months",
                "blocked_asset", "blocked_exit", "blocked_reason", "open_positions")})
            continue
        start, n = {"Long": (2020, 83), "Late": (2024, 35)}[case["span"]]
        paths[key] = series(start, n, ledger.pop(key), case["first12_net_usd"], case["end_usd"])
    check(not ledger and len(paths) == 34 and len(blocked) == 2, "case count")
    return paths, blocked


def measure(key, rows, i):
    market, span, rule, fee = key
    chunk = rows[i:i+12]
    begin = rows[i-1][1] if i else INITIAL
    levels = [begin] + [r[1] for r in chunk]
    changes = [b-a for a, b in zip(levels, levels[1:])]
    end, net = levels[-1], sum(changes)
    worst = changes.index(min(changes))
    check(net == end-begin and len(changes) == 12, "window identity")
    return dict(market=market, span=span, rule=rule, fee=fee, start=chunk[0][0], end=chunk[-1][0],
                opening=money(begin), closing=money(end), closing_kind=chunk[-1][3],
                gain=money(net), monthly_mean=money(net/12), losing=sum(x < 0 for x in changes),
                weakest_month=chunk[worst][0], weakest_change=money(changes[worst]),
                individual_4000_months=sum(x >= 4000 for x in changes),
                gain_ge_48000=int(net >= 48000), ending_ge_88000=int(end >= 88000))


def csv_text(rows):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=rows[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue()


def run():
    paths, blocked = collect()
    starts, later, pairs = [], [], defaultdict(dict)
    for key, rows in sorted(paths.items()):
        market, span, rule, fee = key
        first = measure(key, rows, 0)
        duplicate = span == "early"
        if duplicate:
            check(rows[:16] == paths[market, "full", rule, fee][:16], "early path differs")
        starts.append(dict(first, duplicate_start=int(duplicate), target_met=first["gain_ge_48000"],
                           month16=money(rows[15][1]), month16_kind=rows[15][3],
                           month16_ge_104000=int(rows[15][1] >= 104000),
                           following_months=len(rows)-12, following_gain=money(rows[-1][1]-rows[11][1])))
        if not duplicate:
            pairs[market, span, rule][fee.lower()] = first
        if span in ("full", "Long") or (span == "Late" and rule == "Quiet"):
            for i in range(1, len(rows)-11):
                later.append(measure(key, rows, i))
    matched = []
    for (market, span, rule), combo in sorted(pairs.items()):
        base = combo["standard" if market == "stock" else "base"]
        stress = combo.get("stress")
        if stress:
            check((base["start"], base["end"]) == (stress["start"], stress["end"]), "date mismatch")
        matched.append(dict(market=market, span=span, rule=rule, start=base["start"], end=base["end"],
                            standard=base["closing"], stress=stress["closing"] if stress else "",
                            closing_kind=base["closing_kind"], both_pass=int(base["gain_ge_48000"] and
                            stress["gain_ge_48000"]) if stress else ""))
    groups = defaultdict(lambda: defaultdict(dict))
    for row in later:
        groups[row["market"], row["span"], row["rule"]][row["start"]][row["fee"].lower()] = row
    rolling = []
    for (market, span, rule), months in sorted(groups.items()):
        both = []
        for fees in months.values():
            b, s = fees["standard" if market == "stock" else "base"], fees["stress"]
            check(b["end"] == s["end"], "later mismatch")
            both.append((b, s))
        at_gain = [(b, s) for b, s in both if b["gain_ge_48000"] and s["gain_ge_48000"]]
        tops = [(b, s) for b, s in at_gain if b["ending_ge_88000"] and s["ending_ge_88000"]]
        rolling.append(dict(market=market, span=span, rule=rule, paired=len(both),
                            gain_48000_both=len(at_gain), ending_88000_both=sum(
                            b["ending_ge_88000"] and s["ending_ge_88000"] for b, s in both),
                            both_conditions_both_fees=len(tops),
                            first_joint_example=tops[0] if tops else None))
    completed = [r for r in matched if r["both_pass"] != ""]
    check((len(matched), len(completed)) == (17, 13), "match count")
    report = dict(benchmark_starts=len(starts), first12_met=sum(r["target_met"] for r in starts),
                  first16_met=sum(r["month16_ge_104000"] for r in starts),
                  duplicates=sum(r["duplicate_start"] for r in starts),
                  mark_at_12=sum(r["closing_kind"]=="mark" for r in starts),
                  matched_pairs=len(completed), both_pass=sum(r["both_pass"] for r in completed),
                  missing_stress=len(matched)-len(completed), withheld=blocked, later_context_only=rolling,
                  pins=PINS, code=sha256(Path(__file__).read_bytes()).hexdigest(),
                  plan=sha256((HERE/"Plan.md").read_bytes()).hexdigest())
    return {"Starts.csv": csv_text(starts), "CostPairs.csv": csv_text(matched),
            "Continuing.csv": csv_text(later), "Results.json": json.dumps(report, indent=2)+"\n"}


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12), "Python 3.12")
    check(sys.argv[1:] in ([], ["--save"]), "expected --save or no arguments")
    for filename, contents in run().items():
        target = HERE / filename
        if sys.argv[1:]:
            with target.open("xb") as f:
                f.write(contents.encode("ascii"))
        else:
            check(target.read_bytes() == contents.encode("ascii"), filename+" mismatch")
        print(filename, sha256(contents.encode("ascii")).hexdigest())
