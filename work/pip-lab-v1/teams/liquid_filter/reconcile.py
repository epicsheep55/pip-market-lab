"""Independent crosswalk and post hoc impossibility bound, separate from frozen scoring."""
from collections import Counter
import csv
from datetime import datetime
from io import StringIO
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import study as s

HERE = s.HERE
PINS = {
    "Attempts.csv": "2bb790076e1a28daa61b98226ecbf9e05b7a5338abd37b3672edf9b21d6e58f8",
    "Results.json": "7d0875726c2da039c26932fc6d63cebcb4ef115cccfe8853a2fc0e6cbf8baa8d",
    "critic/Independent.json": "a797fcea04acedf0579a381a86a5cfde38e05a49a0bc22af38a0bc005ee19bc9",
}


def timestamp(x):
    return int(datetime.fromisoformat(x).timestamp())


def compare(prices, ledger, primary, peer, rows):
    matches, holes = [], Counter()
    conflict, raw_gains = [], []
    budget_errors = []
    indexed = [x for x in ledger["outcomes"] if x["phase"] == primary["phase"]]
    book = {k: next(x for x in indexed if x["scenario"] == k) for k in s.COSTS}
    a, b = book["standard"]["trades"], book["stress"]["trades"]
    s.require(len(a) == len(b) == len(rows) == primary["opportunity_count"], "one sale per attempt")
    for attempt, independent, original, other in zip(rows, peer["selection"], a, b, strict=True):
        k = int(attempt["attempt"])
        rank = int(attempt["rank"]) if attempt["rank"] else None
        keep = {"": None, "True": True, "False": False}[attempt["keep"]]
        t = timestamp(attempt["decision"])
        expected = dict(num=k, ts=t, symbol=attempt["symbol"], regime=attempt["regime"],
                        rank=rank, admitted=keep, cutoff=int(attempt["cap"]), eligible=int(attempt["eligible"]),
                        size=original[5], stress_size=other[5])
        s.require(all(independent[key] == value for key, value in expected.items()), f"independent attempt {k}")
        s.require(original[:5] == other[:5] and original[6] == other[6] and original[7] == int(attempt["standard"]),
                  "timing or ratios differ")
        if original[5] != other[5]:
            s.require(not attempt["stress"] and independent["stress_conflicts"] == ["size"], "match coverage")
            conflict.append(k)
        else:
            s.require(other[7] == int(attempt["stress"]), "stress amount")
            if not s.fits(original[5], s.START + sum(matches), "stress"):
                budget_errors.append(k)
            matches.append(other[7])
        if keep is None:
            raw_gains.append(original[7])
            low, high = timestamp(attempt["begin_utc"]), timestamp(attempt["end_exclusive_utc"])
            s.require(low + 15 * 86400 == high == t // 86400 * 86400, "calendar coverage")
            for name in attempt["missing"].split("|"):
                j = prices.names.index(name)
                gaps = [hour for hour in range(low, high, 3600)
                        if not s.valid(prices.bar(j, (hour - prices.start) // 3600))]
                s.require(gaps, "declared gap not found")
                for hour in gaps:
                    holes[name + " " + s.utc(hour)] += 1
    s.require(primary["rank_unknown"] == peer["rank_unknown"] and
              conflict == peer["stress_mismatch"] and not peer["passes"], "independent coverage")
    s.require(budget_errors == peer["paths"]["all"]["stress"]["failed_budget"], "budget on partial arithmetic")
    s.require(sum(matches) == peer["paths"]["all"]["stress"]["known"], "exact-size arithmetic")
    rounding = {}
    cross_checks = 0
    for scenario in s.COSTS:
        left = primary[scenario]
        right = peer["archive"][scenario]
        source = book[scenario]
        s.require(right["net"] == source["net"] and right["display_ratio_cost"] == source["cost_total"]
                  and not right["hold_gaps"] and right["hold_sol"] == left["sol"]["net"], "source totals")
        rounding[scenario] = right["display_ratio_cost"] - right["cost"]
        for strategy, name in (("original", "all"), ("filtered", "filtered"), ("third", "third")):
            my = left[strategy]
            theirs = peer["paths"][name][scenario]
            if conflict and strategy == "original" and scenario == "stress":
                s.require(my["net"] is None and my["closed"] == conflict[0] - 1 and
                          my["closed_net"] == sum(x[7] for x in b[:conflict[0] - 1]), "prefix")
                continue
            for m, n in (("closed", "closed"), ("closed_net", "known"), ("net", "net"), ("wins", "wins"),
                         ("exposure_hours", "exposure_hours"), ("drawdown", "draw"), ("fixed", "fixed"),
                         ("by_asset", "by_asset"), ("without_best", "without_best_trade"),
                         ("without_top_asset", "without_best_asset")):
                s.require(my[m] == theirs[n], (scenario, name, m, my[m], theirs[n]))
            cross_checks += 1
    known = primary["standard"]["filtered"]
    orig = primary["standard"]["original"]
    upper_bound = known["closed_net"] + sum(v for v in raw_gains if v > 0)
    limit = known["closed"] + len(raw_gains)
    s.require(upper_bound < 0 and limit < 100, "claimed impossibility fails")
    return dict(decisions_checked=len(rows), path_totals_compared=cross_checks, missing_rank_count=len(raw_gains),
                invalid_symbol_hours_affecting_attempts=dict(sorted(holes.items())),
                maximum_possible_retained_sales=limit, known_standard_net=known["closed_net"],
                missing_positive_subtotal=sum(max(0, n) for n in raw_gains),
                maximum_possible_standard_change=upper_bound, stress_size_disagreements=conflict,
                original_stress_with_source_sizes=book["stress"]["net"], matched_stress_count=len(matches),
                matched_stress_sum_arithmetic_only=sum(matches), raw_matched_only_budget_breaches=budget_errors,
                original_display_cost_minus_full_precision_cost=rounding,
                avoided_fees_vs_original=None if raw_gains else orig["cost"] - known["cost"],
                gross_change_vs_original=None if raw_gains else known["gross"] - orig["gross"])


def data():
    for line in (HERE / "Frozen.sha256").read_text("ascii").splitlines():
        digest, name = line.split()
        s.checked(HERE / name, digest)
    raw = {name: s.checked(HERE / name, digest) for name, digest in PINS.items()}
    data = json.loads(raw["Results.json"])
    independent = json.loads(raw["critic/Independent.json"])
    all_rows = list(csv.DictReader(StringIO(raw["Attempts.csv"].decode("ascii"))))
    sources, books = s.history()
    checks = {}
    for group in s.PERIODS:
        tape = s.Prices(group, sources[group])
        for w in data["windows"]:
            if w["group"] != group:
                continue
            key = group + " " + w["phase"]
            rows = [a for a in all_rows if a["group"] == group and a["phase"] == w["phase"]]
            checks[key] = compare(tape, books[group], w, independent["windows"][key], rows)
        del tape
    s.require(len(checks) == 4 and sum(x["decisions_checked"] for x in checks.values()) == len(all_rows),
              "crosswalk incomplete")
    result = dict(proof=PINS, money="microdollars", windows=checks,
                  interpretation="The post hoc cap admits every profitable unknown and no losing unknown. "
                                 "It only bounds possible results under a fixed schedule and stakes. "
                                 "Arithmetic-only stress subtotals do not constitute feasible paths.")
    return (json.dumps(result, sort_keys=True, indent=2) + "\n").encode("ascii")


if __name__ == "__main__":
    s.require(sys.argv[1:] in ([], ["--record"]), "mode")
    raw = data()
    dst = HERE / "Reconciled.json"
    if sys.argv[1:]:
        with dst.open("xb") as out:
            out.write(raw)
    s.require(dst.read_bytes() == raw, "changed")
    print("Cross-check PASS", s.sha256(raw).hexdigest())
