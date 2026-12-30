"""Second implementation using saved changes and all ordered peak/trough pairs."""
import csv
from collections import Counter, defaultdict
from datetime import datetime
from hashlib import sha256
from itertools import accumulate, combinations, pairwise
import json
from math import prod
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
DATA = LAB / "pulse33"
REPORT = HERE / "Distribution.json"


def reconstruct():
    stock = json.loads((DATA / "ideas/critic/Check.json").read_bytes())["cases"]
    for case in stock:
        if case["capital"] != 40000:
            continue
        key = "/".join(["stock", case["period"], case["rule"], case["cost"]])
        yield key, [r["month"] for r in case["monthly"]], [
            40000.] + [float(r["closing"]) for r in case["monthly"]]
    changes = defaultdict(dict)
    with (DATA / "robustness/Months.csv").open(newline="", encoding="utf8") as source:
        for row in csv.DictReader(source):
            if float(row["budget_usd"]) == 40000:
                key = "/".join(["crypto", row["span"], row["strategy"], row["cost"]])
                assert row["month"] not in changes[key]
                changes[key][row["month"]] = float(row["change_usd"])
    for key, flow in changes.items():
        months = sorted(flow)
        yield key, months, list(accumulate((flow[m] for m in months), initial=40000.))


def max_disjoint(end_dates):
    # Weighted interval scheduling with unit weights on the month grid.
    indexes = set()
    for end in end_dates:
        date = datetime.strptime(end, "%Y-%m")
        indexes.add(date.year * 12 + date.month)
    best = defaultdict(int)
    for t in range(min(indexes, default=0), max(indexes, default=0) + 1):
        best[t] = max(best[t - 1], best[t - 12] + int(t in indexes))
    return max(best.values())


def verify():
    report = json.loads(REPORT.read_bytes())
    seen, all_ends = set(), set()
    scored = Counter()
    categories = Counter()
    outcomes = {"gain": [], "factor": []}
    repetitions = []
    for name, months, values in reconstruct():
        assert name not in seen
        seen.add(name)
        ref = report["paths"][name]
        touches = [n for n, val in enumerate(values) if val >= 88000]
        assert ref["first_88000_elapsed"] == min(touches, default=None)
        if touches:
            assert ref["first_88000_month"] == months[min(touches) - 1]
            assert ref["later_months_below_88000"] == len(values) - min(touches) - len(touches)
        for n in (12, 16, 28):
            assert ref[f"m{n}_met"] == (values[n] >= 40000 + 4000 * n)
        for field, points in [
            ("first12", values[:13]), ("first16", values[:17]), ("next12", values[16:29]),
            ("all", values), ("later", values[12:]),
        ]:
            r = ref[field]
            dd = 100 * max(0, max((a - b) / a for a, b in combinations(points, 2)))
            assert abs(float(r["drawdown_pct"]) - dd) < .00501
            assert abs(float(r["net"]) - points[-1] + points[0]) < .00501
            assert abs(float(r["end"]) - points[-1]) < .00501
            increments = [b - a for a, b in pairwise(points)]
            assert sum(x < 0 for x in increments) == r["losing"]
            assert abs(float(r["worst_net"]) - min(increments)) < .00501
        if "/cash/" in name.lower():
            assert all(x == 40000 for x in values)
            continue
        factor_hits, gain_hits = [], []
        for j in range(12, len(values)):
            changes = [b - a for a, b in pairwise(values[j - 12:j + 1])]
            ratios = [b / a for a, b in pairwise(values[j - 12:j + 1])]
            end = months[j - 1]
            all_ends.add(end)
            gain = sum(changes) >= 48000
            factor = prod(ratios) >= 2.2
            categories["both" if gain and factor else "gain_only" if gain else "factor_only" if factor else "neither"] += 1
            scored["anchored"] += j % 12 == 0
            if gain:
                outcomes["gain"].append(end)
                gain_hits.append(end)
                scored["gain_omitted"] += sum(sorted(changes)[:-1]) >= 48000
            if factor:
                outcomes["factor"].append(end)
                factor_hits.append(end)
                scored["factor_omitted"] += prod(sorted(ratios)[:-1]) >= 2.2
                if j + 12 < len(values) and values[j + 12] >= 2.2 * values[j]:
                    repetitions.append([name, end, months[j + 11]])
        assert factor_hits == ref["rolling"]["factor"]["ends"]
        assert gain_hits == ref["rolling"]["gain"]["ends"]
    assert seen == set(report["paths"])
    assert set(report["withheld"]) == {"crypto/Long/Quiet/Base", "crypto/Long/Quiet/Stress"}
    grouped = report["group_windows"]["all_invested"]
    assert categories.total() == grouped["windows"] and len(all_ends) == grouped["unique_end_months"]
    assert max_disjoint(all_ends) == grouped["max_disjoint_windows"]
    assert scored["anchored"] == grouped["anchored_years"]
    for side, ends in outcomes.items():
        assert max_disjoint(ends) == len(grouped[side]["maximum_disjoint"])
        assert scored[side + "_omitted"] == grouped[side]["hits_without_strongest_month"]
        assert len(ends) == grouped[side]["hits"]
    assert len(repetitions) == grouped["factor"]["next_year_also_met"]
    return {"source_sha256": sha256(REPORT.read_bytes()).hexdigest(),
            "checker_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
            "paths_matched": len(seen), "intervals_checked": 5 * len(seen),
            "window_overlap": dict(categories), "factor_repeat_pairs": repetitions,
            "maximum_disjoint_by_dynamic_programming": {k: max_disjoint(v) for k, v in outcomes.items()}}


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    text = json.dumps(verify(), indent=2, sort_keys=True) + "\n"
    verification = HERE / "Check.json"
    if sys.argv[1:] == ["--write"]:
        with verification.open("x", encoding="utf-8", newline="\n") as file:
            file.write(text)
    else:
        assert not sys.argv[1:] and verification.read_text(encoding="utf8") == text
    print(text)
