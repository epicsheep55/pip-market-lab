"""PIP-283 post-seal comparison. No imports from the operator or old studies."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal as D, ROUND_HALF_EVEN
from hashlib import sha256
import json
from pathlib import Path
import sys

from exact import (FIELDS, HERE, KEY, PLAN, TESTS, display, forward, require,
                   schedule, verified_source)
from reference import encoded, newfile, rendertable

OP = PLAN.parent
R = HERE / "Receipt.json"
REF = HERE / "Reference.csv"
SUM = HERE / "Summary.csv"
OPCASES = OP / "Cases.csv"
OPSTATS = OP / "Summary.json"
PINS = {
    R: "0d7d3a4c5980ad0bc1ee318e5c54a71048a99dcfc0840ba6e2949b42445a6ba5",
    OPCASES: "55a4eb6b64fa7f051901060620dbe9a303253459cc79efefdafff02969a66cfc",
    OPSTATS: "f15f95c8650d42b1e44f19fd0582ebe4f4311d3fc70e322444995ad730d698be",
}
PRIMARY = ("Balanced", "Base", "observed", "15", "10", "1000")
WINDOWS = {"all": "all", "common": "common", "separate": "disjoint", "late": "later"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON key")
    return result


def obj(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def readcsv(file, keys, expected_rows, header=None):
    rows = {}
    with file.open(encoding="ascii", newline="") as fd:
        rd = csv.DictReader(fd)
        if header:
            require(tuple(rd.fieldnames) == header, "Unexpected headers")
        for row in rd:
            k = tuple(row[x] for x in keys)
            require(None not in row and None not in row.values() and k not in rows,
                    "Duplicate or malformed record")
            rows[k] = row
    require(len(rows) == expected_rows, "Missing rows")
    return rows


def row_match(reference):
    rows = readcsv(OPCASES, KEY, 52800, FIELDS)
    require(reference.keys() == rows.keys(), "Cohorts differ")
    counts = Counter()
    maxdiff = D(0)
    halfcent = D(".005")
    for key, actual in rows.items():
        wanted = reference[key]
        for field in FIELDS:
            if actual[field] != wanted[field]:
                counts[field] += 1
        a, b = D(actual["capital"]), D(wanted["capital"])
        require(a.is_finite() and b.is_finite(), "Nonfinite balance")
        maxdiff = max(maxdiff, abs(a-b))
        halfcent = min(halfcent, abs(b % D(".01") - D(".005")))
        if a.quantize(D(".01")) != b.quantize(D(".01")):
            counts["capital_rounded_to_cents"] += 1
    return dict(row_count=len(rows), row_fields=len(rows)*len(FIELDS),
                max_capital_abs_dollars=format(maxdiff, "f"),
                nearest_halfcent_distance_dollars=format(halfcent, "f"),
                mismatches=dict(counts))


def flat(d):
    if isinstance(d, dict):
        for key, value in d.items():
            for path, x in flat(value):
                yield (key, *path), x
    elif isinstance(d, list):
        for i, value in enumerate(d):
            for path, x in flat(value):
                yield (i, *path), x
    else:
        yield (), d


def windows(cases, label, key):
    if label == "common":
        return [c for c in cases if 1928 <= int(c["start"]) <= 1974]
    if label == "later":
        return [c for c in cases if int(c["start"]) >= 1958]
    if label == "disjoint":
        starts = range(1928, 2024, int(key[3]) + int(key[4]))
        return [c for c in cases if int(c["start"]) in starts]
    require(label == "all", "Unknown cohort subset")
    return cases


def grid_match(reference, stats):
    # Compare all derived scalars. Use pre-sealed quantiles, counts and statuses.
    summaries = readcsv(SUM, (*KEY[:-1], "subset", "rule"), 9600)
    by_case = defaultdict(list)
    for k, row in reference.items():
        by_case[k[:-1]].append(row)
    ruled = {}
    for k, cases in by_case.items():
        opt = {}
        for op_window, name in WINDOWS.items():
            cohort = windows(cases, name, k)
            starts = [int(c["start"]) for c in cohort]
            balances = sorted(D(c["capital"]) for c in cohort)
            middle = balances[(len(cohort)-1)//2]
            metrics = dict(n=len(cohort), first=min(starts), last=max(starts),
                           cap=int((100*middle).quantize(D(1), rounding=ROUND_HALF_EVEN)))
            for kind in TESTS:
                stat = summaries[(*k, name, kind)]
                require(metrics["n"] == int(stat["histories"]), "Different denominators")
                credited = [int(c[kind] or "0") for c in cohort]
                metrics[kind] = dict(
                    full=[int(stat[x]) for x in ("full", "outside_1000", "outside_2000")],
                    minmax=[min(credited), max(credited)],
                    nulls=int(stat["impossible"]),
                    q=[int(stat["limit_q"+p]) for p in ("1","2","3")])
            opt[op_window] = metrics
        ruled["|".join(k)] = opt
    counters = obj(R)["counters"]
    wanted = dict(grid=ruled, sensitivity={
        "raised_capital": counters["replacement_better"],
        "lowered_capital": counters["replacement_worse"],
        "unchanged": counters["replacement_same"]})
    actual = {k: stats[k] for k in wanted}
    require(ruled.keys() == actual["grid"].keys(), "Missing or extra groups")
    mismatch = Counter()
    n = 0
    for group, grid in ruled.items():
        left = dict(flat(grid))
        right = dict(flat(actual["grid"][group]))
        require(left.keys() == right.keys(), "Unexpected summary field")
        n += len(left)
        for k, value in left.items():
            if type(right[k]) is not int or right[k] != value:
                mismatch[".".join(map(str, k))] += 1
    require(wanted["sensitivity"].keys() == actual["sensitivity"].keys(), "Diagnostic shape")
    for k, value in wanted["sensitivity"].items():
        if type(actual["sensitivity"][k]) is not int or actual["sensitivity"][k] != value:
            mismatch[k] += 1
    return dict(scenarios=len(ruled), subsets=len(ruled)*len(WINDOWS), grid_fields=n,
                sensitivity_fields=len(wanted["sensitivity"]), mismatches=dict(mismatch))


def zero_test(initial, floor, factors):
    # Identify the earliest violated constraint on the path without any withdrawal.
    b = initial
    if b < floor:
        return "already_below_contributions", 0
    for year, factor in enumerate(factors, 1):
        b *= factor
        if b < floor:
            return "below_contributions_later", year
    if b < initial:
        return "below_handoff_only", len(factors)
    return "feasible", None


def primary(reference):
    # Supplemental diagnostics computed only after the independent seal.
    markets = verified_source()
    schedules = {year: schedule(m, "Balanced", "Base") for year, m in markets.items()}
    rows = []
    for k, case in reference.items():
        if k[:-1] != PRIMARY:
            continue
        start = int(case["start"])
        factors = [schedules[y][1] for y in range(start, start+15)]
        initial = forward(factors, schedules[start][0], 1000)
        require(display(initial) == case["capital"], "Primary handoff mismatch")
        payout = [schedules[y][2] for y in range(start+15, start+25)]
        status, when = zero_test(initial, 220_000, payout)
        require((status == "feasible") == bool(case["both"]), "Both floor mismatch")
        require((status in ("feasible", "below_handoff_only")) ==
                bool(case["contributions"]), "Contributions floor mismatch")
        result = dict(start=start, first_spending_year=start+15, final_close=start+24,
                      capital=case["capital"], zero_draw_status=status,
                      first_breach_after_years=when)
        for kind in TESTS:
            ceiling = case[kind]
            result[kind+"_cents"] = ceiling
            result[kind+"_outside_cents"] = max(400000-int(ceiling), 0) if ceiling else None
        rows.append(result)
    require(len(rows) == 72, "Primary coverage")
    ranked = sorted(rows, key=lambda c: int(c["both_cents"] or "0"))
    valid = [r for r in ranked if r["both_cents"]]
    coverage = Counter(r["zero_draw_status"] for r in rows)
    rank = ranked[(len(ranked)-1)//2]
    cash_needed = sorted(r["both_outside_cents"] for r in valid)
    info = dict(primary="|".join(PRIMARY), statuses=dict(coverage),
                all_start_support_median_cents=int(rank["both_cents"] or 0),
                outside_at_support_median_cents=rank["both_outside_cents"],
                outside_feasible_median_cents=cash_needed[(len(valid)-1)//2],
                lowest_positive_start=valid[0]["start"], highest_start=valid[-1]["start"])
    return info, rendertable(rows)


def main():
    require(sys.version_info[:2] == (3, 12), "Use Python 3.12")
    for file, expected in PINS.items():
        require(digest(file) == expected, f"Changed {file.name}")
    receipt = obj(R)
    for name, expected in receipt["outputs_sha256"].items():
        require(digest(HERE / name) == expected, f"Changed {name}")
    require(digest(HERE/"Lock.json") == receipt["lock_sha256"], "Reference lock changed")
    stats = obj(OPSTATS)
    for name, expected in stats["pins"].items():
        require(name in {"Cases.csv", "Receipt.json", "Seal.json", "summary.py"} and
                digest(OP / name) == expected, "Operator source changed")
    require(stats["task"] == "PIP-283", "Incorrect study")
    reference = readcsv(REF, KEY, 52800, FIELDS)
    case_rows = row_match(reference)
    grid = grid_match(reference, stats)
    primary_record, primary_table = primary(reference)
    results = dict(operator_cases=digest(OPCASES), operator_summary=digest(OPSTATS),
                   reference_receipt=digest(R), comparison_code=digest(Path(__file__)),
                   primary_csv=sha256(primary_table).hexdigest(), ledger=case_rows,
                   summary=grid, primary=primary_record, study="PIP-283",
                   total_fields=case_rows["row_fields"] + grid["grid_fields"] + grid["sensitivity_fields"])
    for name, data in (("Primary.csv", primary_table), ("Comparison.json", encoded(results))):
        path = HERE / name
        if not path.exists():
            newfile(path, data)
        require(path.read_bytes() == data, "Comparison changed")
    print(encoded(results).decode())
    require(not case_rows["mismatches"] and not grid["mismatches"], "Differences require review")


if __name__ == "__main__":
    main()
