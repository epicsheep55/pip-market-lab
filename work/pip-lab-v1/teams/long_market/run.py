"""Run from the study folder. --seal creates a one-time read-only-input receipt."""
import csv
import datetime as dt
import io
import json
import platform
import statistics as stats
import sys
from collections import Counter
from pathlib import Path

import model as m

DIR = m.HERE
SOURCES = ["Source.json", "private/histret.html", "Plan.md", "model.py", "run.py", "test_model.py", "collect.py"]
SCHEMA = ["strategy", "cost", "growth", "start", "removed", "first_gain", "first_three",
          "first_average", "first_160k", "growth_end", "growth_losses", "worst_gain", "drawdown",
          "full", "partial", "zero", "streak", "paid", "end", "spend_earned", "low_close",
          "floor_kept", "capital_kept", "every_year", "profit", "capacity", "required_floor",
          "required_capital", "adverse"]


def stamp():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def dump(data):
    return (json.dumps(data, indent=2, allow_nan=False) + "\n").encode("utf-8")


def same_or_new(name, content):
    target = DIR / name
    if target.exists():
        assert target.read_bytes() == content, f"Mismatch in archived {name}"
    else:
        with target.open("xb") as fp:
            fp.write(content)


def as_csv(rows, schema=None):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=schema if schema else rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: format(v, ".10f") if isinstance(v, float) else v for k,v in row.items()})
    return out.getvalue().encode("utf-8")


def med(items):
    a = list(items)
    return round(stats.median(a), 2) if a else None


def describe(rows):
    if not rows:
        return {"n": 0}
    def count(k):
        return sum(bool(r[k]) for r in rows)
    def median(k):
        return med(r[k] for r in rows if r[k] is not None)
    return {
        "n": len(rows), "first_year_earned": sum(r["first_gain"] == 1 for r in rows),
        "ever_earned": count("first_gain"), "median_age_if_hit": median("first_gain"),
        "three_consecutive": count("first_three"), "since_launch_average": count("first_average"),
        "ever_160k": count("first_160k"), "at_least_1200k": sum(r["growth_end"] >= 1_200_000 for r in rows),
        "growth_end_min": round(min(r["growth_end"] for r in rows), 2),
        "growth_end_median": median("growth_end"),
        "growth_end_max": round(max(r["growth_end"] for r in rows), 2),
        "eight_dollar_scaled_median": med(r["growth_end"] * 8 / m.FLOOR for r in rows),
        "growth_losses_median": median("growth_losses"),
        "worst_annual_change": round(min(r["worst_gain"] for r in rows), 2),
        "max_drawdown_percent": round(100*max(r["drawdown"] for r in rows), 2),
        "full_count_median": median("full"), "paid_median": median("paid"), "end_median": median("end"),
        "all_paid": sum(r["full"] == m.PAYOUT for r in rows),
        "floor_kept": count("floor_kept"), "capital_kept": count("capital_kept"),
        "every_year": count("every_year"), "median_spend_years_earned": median("spend_earned"),
        "capacity_infeasible": sum(r["capacity"] is None for r in rows),
        "annual_capacity_median_zero_for_infeasible": med((r["capacity"] or 0) for r in rows),
        "annual_capacity_min_zero_for_infeasible": round(min(r["capacity"] or 0 for r in rows), 2),
        "median_required_floor": median("required_floor"),
        "median_required_capital_if_finite": median("required_capital"),
        "no_finite_required_capital": sum(r["required_capital"] is None for r in rows),
        "nonadverse_replacements": sum(r["adverse"] == 0 for r in rows),
    }


def summarize(rows, omitted, audit):
    buckets = {}
    for row in rows:
        key = (row["strategy"], row["cost"], row["growth"], row["removed"] is not None)
        buckets.setdefault(key, []).append(row)
    def bucket(strategy, cost="Base", growth=40, moved=False):
        return buckets.get((strategy, cost, growth, moved), [])
    tables, comparison, disjoint = [], [], []
    for growth in m.AGES:
        for cost in m.STRATA:
            for moved in (False, True):
                for strategy in m.STRATEGIES:
                    cohort = bucket(strategy, cost, growth, moved)
                    main = describe(cohort)
                    common = describe([r for r in cohort if r["start"] <= m.COMMON_LAST])
                    tables.append(dict(strategy=strategy, cost=cost, growth=growth, strongest_replaced=int(moved),
                                       **main, **{"common_"+k:v for k,v in common.items()}))
                    disjoint.extend(r for r in cohort if (r["start"]-m.FIRST)%(growth+m.PAYOUT)==0)
                equity = bucket("Equity", cost, growth, moved)
                reserve = bucket("Reserve", cost, growth, moved)
                assert [r["start"] for r in equity] == [r["start"] for r in reserve]
                if not moved:
                    assert all(a["growth_end"] == b["growth_end"] for a,b in zip(equity,reserve))
                for metric in ("floor_kept", "capital_kept"):
                    outcomes = Counter((a[metric], b[metric]) for a,b in zip(equity,reserve))
                    comparison.append(dict(growth=growth,cost=cost,strongest_replaced=int(moved),metric=metric,
                                           n=len(equity),both=outcomes[1,1],equity_only=outcomes[1,0],
                                           reserve_only=outcomes[0,1],neither=outcomes[0,0]))
    primary = {}
    for strategy in m.STRATEGIES:
        reg = bucket(strategy)
        primary[strategy] = {
            "diagnostic": strategy in m.DIAGNOSTIC, "base": describe(reg),
            "through_1940": describe([r for r in reg if r["start"] <= 1940]),
            "after_1940": describe([r for r in reg if r["start"] > 1940]),
            "stress": describe(bucket(strategy,"Stress")),
            "base_without_best": describe(bucket(strategy,"Base",40,True)),
            "stress_without_best": describe(bucket(strategy,"Stress",40,True)),
        }
    info = {
        "task": "PIP-273", "protocol": "LM-US-01", "scope": "US real annual, no monthly inference",
        "source": json.loads((DIR / "Source.json").read_text(encoding="utf-8")), "coverage": audit,
        "growth_years": list(m.AGES), "spending_years": m.PAYOUT, "principal": m.FLOOR, "annual_draw": m.PAY,
        "missing_windows": omitted, "cohort_windows": sum(
            len(bucket("Equity", growth=g)) for g in m.AGES
        ), "matched_starts_through": m.COMMON_LAST, "strategies": len(m.STRATEGIES),
        "cost_profiles": len(m.STRATA), "paths_including_best_year_removals": len(rows),
        "diagnostics_only": list(m.DIAGNOSTIC), "verified_executable_round_trips": 0,
        "paid_live": 0, "monthly_coverage": None, "international_cohorts": None,
        "primary_40": primary, "equity_vs_reserve": comparison,
        "lead": "long_market", "independent_reproduction": "critic", "source_review": "source",
    }
    return {"Cohorts.csv":as_csv(rows,SCHEMA), "Summary.json":dump(info),
            "Horizon.csv":as_csv(tables), "Disjoint.csv":as_csv(disjoint, SCHEMA),
            "Comparison.csv":as_csv(comparison)}


def main():
    assert sys.version_info[:2] == (3,12)
    lock = DIR / "Lock.json"
    hashes = {k:m.sha(DIR/k) for k in SOURCES}
    if sys.argv[1:] == ["--seal"]:
        assert not lock.exists()
        same_or_new("Lock.json", dump(dict(sealed_utc=stamp(),inputs=hashes,python=platform.python_version())))
        print("Locked", m.sha(lock))
        return
    assert not sys.argv[1:]
    assert hashes == json.loads(lock.read_bytes())["inputs"]
    data, audit = m.table()
    rows, omitted = m.enumerate_paths(data)
    artifacts = summarize(rows, omitted, audit)
    for name, content in artifacts.items():
        same_or_new(name, content)
    outputs = {key:m.sha(DIR/key) for key in artifacts}
    receipt = DIR/"Receipt.json"
    if receipt.exists():
        prior = json.loads(receipt.read_bytes())
        assert prior["outputs"] == outputs and prior["lock_sha256"] == m.sha(lock)
    else:
        same_or_new("Receipt.json", dump(dict(scored_utc=stamp(),lock_sha256=m.sha(lock),outputs=outputs)))
    print(len(rows), "paths,", len(omitted), "omitted windows,", audit)


if __name__ == "__main__":
    main()
