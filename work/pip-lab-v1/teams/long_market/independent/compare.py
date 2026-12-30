"""Reconcile the independent, pre-frozen ledger with the lead's tables."""
import csv
import json
from statistics import median
from collections import defaultdict, Counter
from decimal import Decimal as D
from itertools import product
from rebuild import (HERE, HORIZONS, PRICE, WEIGHTS, file_hash, preliminary, prices,
                     read_checked, reconstruct, signature, write_once)
from ordering import audit


def percentile(values):
    return median(values) if values else None


def aggregate(rows):
    def seq(field):
        return [r[field] for r in rows if r[field] is not None]
    def present(field):
        return len(seq(field))
    capacities = [r["capacity"] or 0 for r in rows]
    return dict(
        n=len(rows), first_year_earned=seq("first_gain").count(1), ever_earned=present("first_gain"),
        median_age_if_hit=percentile(seq("first_gain")), three_consecutive=present("first_three"),
        since_launch_average=present("first_average"), ever_160k=present("first_160k"),
        at_least_1200k=sum(value >= 1_200_000 for value in seq("growth_end")),
        growth_end_min=min(seq("growth_end")), growth_end_median=median(seq("growth_end")),
        growth_end_max=max(seq("growth_end")), eight_dollar_scaled_median=median(seq("growth_end")) / 5_000,
        growth_losses_median=median(seq("growth_losses")), worst_annual_change=min(seq("worst_gain")),
        max_drawdown_percent=max(seq("drawdown")) * 100, full_count_median=median(seq("full")),
        paid_median=median(seq("paid")), end_median=median(seq("end")), all_paid=seq("full").count(20),
        floor_kept=sum(seq("floor_kept")), capital_kept=sum(seq("capital_kept")),
        every_year=sum(seq("every_year")), median_spend_years_earned=median(seq("spend_earned")),
        capacity_infeasible=len(rows) - present("capacity"),
        annual_capacity_median_zero_for_infeasible=median(capacities),
        annual_capacity_min_zero_for_infeasible=min(capacities),
        median_required_floor=median(seq("required_floor")),
        median_required_capital_if_finite=percentile(seq("required_capital")),
        no_finite_required_capital=len(rows) - present("required_capital"),
        nonadverse_replacements=seq("adverse").count(0))


def table(name):
    with (HERE.parent / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def match():
    ledger, source = reconstruct()
    frozen = json.loads((HERE / "Frozen.json").read_text())
    assert signature(ledger) == frozen["ledger_sha256"] and preliminary(ledger) == frozen["results"]
    assert source == frozen["source_checks"]
    assert audit() == json.loads((HERE / "OrderSensitivity.json").read_text())
    receipt = json.loads((HERE.parent / "Receipt.json").read_text())
    assert file_hash(HERE.parent / "Lock.json") == receipt["lock_sha256"]
    assert receipt["lock_sha256"] == "c54a9fd95f6b7a8d41a2f5d822d9f36cc5bf4ed0db16b17ae5a7ee3eb073a967"
    for name, digest in receipt["outputs"].items():
        assert file_hash(HERE.parent / name) == digest
    records, _ = read_checked()
    factors = {(s, c):prices(s, PRICE.index(c), records)[1] for s, c in product(WEIGHTS, PRICE)}
    by_start, groups = {}, defaultdict(list)
    for r in ledger:
        y, s, c, h, b = r["removed"], r["strategy"], r["cost"], r["growth"], r["start"]
        policy = "Equity" if s == "Reserve" and y is not None and y < b+h else s
        r["adverse"] = int(factors[policy,c][y] > factors["Cash",c][y]) if y is not None else None
        key = (s, c, h, int(bool(y)), b)
        assert key not in by_start
        by_start[key] = r
        groups[key[:-1]].append(r)

    tally, differences, maxima = Counter(), [], defaultdict(D)
    rounded_dollars = Counter()

    def check(name, key, expected, given):
        assert set(expected) == set(given), (name, set(expected)^set(given))
        for column, value in expected.items():
            tally[name] += 1
            theirs = given[column]
            if value is None:
                correct = theirs is None or theirs == ""
            elif isinstance(value, str):
                correct = value == theirs
            elif theirs in (None, ""):
                correct = False
            else:
                gap = abs(D(str(theirs)) - D(str(value)))
                if isinstance(value, int) or isinstance(value, float):
                    correct = gap == 0
                elif name in ("Cohorts", "Disjoint"):
                    correct = gap <= (D(".000000000051") if column=="drawdown" else D(".01"))
                    if name == "Cohorts":
                        maxima[column] = max(maxima[column], gap)
                        if column != "drawdown" and round(D(str(theirs)), 2) != round(value, 2):
                            rounded_dollars[column] += 1
                else:
                    correct = gap <= D(".005001")
            if not correct:
                differences.append([name, list(key), column, str(value), str(theirs)])

    for name in ("Cohorts", "Disjoint"):
        keys = set(by_start)
        if name == "Disjoint":
            keys = {k for k in keys if (k[-1] - 1928) % (k[2] + 20) == 0}
        for row in table(name + ".csv"):
            key = row["strategy"], row["cost"], int(row["growth"]), int(bool(row["removed"])), int(row["start"])
            keys.remove(key)
            check(name, key, by_start[key], row)
        assert not keys

    remaining = set(groups)
    for row in table("Horizon.csv"):
        s, c = row["strategy"], row["cost"]
        h, replaced = int(row["growth"]), int(row["strongest_replaced"])
        key = (s,c,h,replaced)
        remaining.remove(key)
        members = groups[key]
        common = aggregate([r for r in members if r["start"] <= 1954])
        check("Horizon", key, dict(strategy=s, cost=c, growth=h, strongest_replaced=replaced, **aggregate(members),
                                   **{"common_"+k:v for k,v in common.items()}), row)
    assert not remaining
    summary = json.loads((HERE.parent / "Summary.json").read_text())
    assert summary["coverage"]["complete_years"] == source["complete_years"] == 96
    assert summary["coverage"]["selected_fields"] == source["percentage_fields"]
    assert summary["coverage"]["real_rounding_agreements"] == source["nominal_real_pair_checks"]
    assert summary["coverage"]["max_discrepancy_bp"] == round(source["largest_recomputed_gap_bp"], 6)
    assert summary["paths_including_best_year_removals"] == len(ledger)
    assert summary["missing_windows"] == [] and summary["coverage"]["missing_years"] == []
    assert summary["monthly_coverage"] is None and summary["international_cohorts"] is None
    for strategy in WEIGHTS:
        primary = summary["primary_40"][strategy]
        assert primary["diagnostic"] == (strategy in {"House", "Gold", "FourWay"})
        for label, cost, removed in (("base","Base",0), ("stress","Stress",0),
                                     ("base_without_best","Base",1), ("stress_without_best","Stress",1),
                                     ("through_1940","Base",0), ("after_1940","Base",0)):
            group = groups[(strategy, cost, 40, removed)]
            if label == "through_1940":
                group = [r for r in group if r["start"] <= 1940]
            elif label == "after_1940":
                group = [r for r in group if r["start"] > 1940]
            check("Primary", (strategy, label), aggregate(group), primary[label])
    for name, dataset in (("Comparison", table("Comparison.csv")), ("SummaryPairs", summary["equity_vs_reserve"])):
        remaining = set(product(HORIZONS, PRICE, (0, 1), ("capital_kept", "floor_kept")))
        for pair in dataset:
            h,c,x,m = int(pair["growth"]),pair["cost"],int(pair["strongest_replaced"]),pair["metric"]
            key = h,c,x,m
            remaining.remove(key)
            eq = {r["start"] for r in groups[("Equity",c,h,x)] if r[m]}
            rv = {r["start"] for r in groups[("Reserve",c,h,x)] if r[m]}
            n = 77 - h
            check(name, key, dict(growth=h,cost=c,strongest_replaced=x,metric=m,n=n,both=len(eq&rv),
                                  equity_only=len(eq-rv),reserve_only=len(rv-eq),neither=n-len(eq|rv)), pair)
        assert not remaining
    return dict(paths=len(ledger), matched_source=source,
                checks_per_table=dict(tally), maximum_absolute_gaps={k:float(v) for k,v in maxima.items()},
                nearest_cent_differences=dict(rounded_dollars), mismatches=len(differences),
                first_mismatches=differences[:10],
                independent_sha256={k:file_hash(HERE / k) for k in
                                    ("Lock.json", "Frozen.json", "OrderSensitivity.json", "compare.py")},
                lead_outputs=receipt["outputs"])


if __name__ == "__main__":
    result = match()
    print(json.dumps(result, indent=2))
    assert not result["mismatches"]
    if (HERE / "Receipt.json").exists():
        recorded = json.loads((HERE / "Receipt.json").read_text())
        del recorded["time_utc"]
        assert recorded == result
    else:
        write_once("Receipt.json", result)
