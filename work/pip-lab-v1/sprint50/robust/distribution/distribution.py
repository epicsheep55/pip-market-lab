"""Read only the frozen monthly balances and study summaries. Python 3.12."""
import csv
from collections import defaultdict
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2] / "pulse33"
PINS = {
    "ideas/critic/Check.json": "b205cfd98b6709edf50c44d517828c8541013b929464d47eff94010415a0e403",
    "ideas/Result.json": "a4b2cfc48ad924207c478e8a4d752f185b3ee3d5d8164fa794457ae119f9c5c1",
    "robustness/Months.csv": "6a2fe5361a1a1ef39f95a0e78471e09fe68c2f4ff43ad5a6295eaef556624d71",
    "robustness/Result.json": "db370e3aca09244930ee95b479200c672df440eedc2bd28b6eefbe80e0a180af",
    "operator/roadmap/Income.json": "7d975918f60fd091dde4e69b6050b6da9d47a0c054177c917aab1d9499635c70",
}
START = D(40000)
TARGET = D(4000)
GOAL = START + 12 * TARGET
MULTIPLE = GOAL / START


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def usd(x):
    return format(x, ".2f")


def month_id(x):
    year, month = map(int, x.split("-"))
    assert x == f"{year:04}-{month:02}" and 1 <= month <= 12
    return year * 12 + month


def period(dates, values, i, j):
    """Between marks i and j, including opening capital in the high-water mark."""
    hi = i
    draw = D(0)
    peak = trough = None
    diff = {}
    for k in range(i + 1, j + 1):
        diff[k] = values[k] - values[k - 1]
        if values[k] > values[hi]:
            hi = k
        loss = 1 - values[k] / values[hi]
        if loss > draw:
            peak, trough, draw = dates[hi], dates[k], loss
    worst = min(diff, key=diff.get)
    best = max(diff, key=diff.get)
    lowest = min(diff, key=values.__getitem__)
    return {
        "from": dates[i + 1], "to": dates[j], "months": j - i,
        "start": usd(values[i]), "end": usd(values[j]), "net": usd(values[j] - values[i]),
        "mean": usd((values[j] - values[i]) / (j - i)),
        "losing": sum(x < 0 for x in diff.values()),
        "at_least_4000": sum(x >= TARGET for x in diff.values()),
        "worst": dates[worst], "worst_net": usd(diff[worst]),
        "best": dates[best], "best_net": usd(diff[best]),
        "lowest_close": usd(values[lowest]), "lowest_month": dates[lowest],
        "change_to_lowest_close": usd(values[lowest] - values[i]),
        "drawdown_pct": usd(100 * draw), "drawdown_peak": peak, "drawdown_trough": trough,
    }


def source_paths():
    for key, expected in PINS.items():
        assert digest(ROOT / key) == expected, key
    stocks = json.loads((ROOT / "ideas/Result.json").read_bytes(), parse_float=D)["accounts"]["40000"]
    for case in json.loads((ROOT / "ideas/critic/Check.json").read_bytes())["cases"]:
        if case["capital"] != 40000:
            continue
        span, rule, cost = case["period"], case["rule"], case["cost"]
        account = stocks[cost + ("" if span == "full" else "_" + span)][rule]
        dates = [r["month"] for r in case["monthly"]]
        values = [D(r["closing"]) for r in case["monthly"]]
        assert (dates[0], dates[-1]) == ("2021-01" if span == "late" else "2016-01",
                                         "2020-12" if span == "early" else "2026-06")
        assert D(case["cash"]) == values[-1] and len(dates) == account["months"]
        assert abs(values[-1] - account["cash"]) < D("0.000001")
        assert abs(values[11] - START - account["first_12_net"]) < D("0.000001")
        yield ("stock", span, rule, cost), dates, values, (
            account["losing_months"], account["months_at_least_4000"], account["drawdown_pct"])
    rows = defaultdict(list)
    with (ROOT / "robustness/Months.csv").open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            if D(row["budget_usd"]) == START:
                rows[(row["span"], row["strategy"], row["cost"])].append(row)
    for case in json.loads((ROOT / "robustness/Result.json").read_bytes())["cases"]:
        if D(case["budget_usd"]) != START:
            continue
        key = case["span"], case["strategy"], case["cost"]
        if case["status"] == "withheld":
            assert key not in rows and case["end_usd"] is None and case["open_positions"] == 3
            yield ("crypto", *key), [], [], {field: case[field] for field in (
                "status", "blocked_exit", "blocked_asset", "blocked_reason", "completed_months",
                "open_positions", "end_usd")}
            continue
        account = rows.pop(key)
        dates = [r["month"] for r in account]
        assert (dates[0], dates[-1]) == ("2024-01" if key[0] == "Late" else "2020-01", "2026-11")
        values = [D(r["liquidation_usd"]) for r in account]
        for prev, end, r in zip([START] + values[:-1], values, account, strict=True):
            assert abs(end - prev - D(r["change_usd"])) <= D("0.000000000002")
        assert D(account[-1]["cash_usd"]) == values[-1] and int(account[-1]["open_positions"]) == 0
        assert len(dates) == case["months"] and usd(values[-1]) == case["end_usd"]
        assert usd(values[11] - START) == case["first12_net_usd"]
        yield ("crypto", *key), dates, values, (
            case["loss_months"], case["reached_4000_months"], D(case["drawdown_pct"]))
    assert not rows


def disjoint(ends):
    chosen = []
    for end in sorted(set(ends)):
        if not chosen or month_id(end) - month_id(chosen[-1]) >= 12:
            chosen.append(end)
    return chosen


def overlap(windows):
    out = {"windows": len(windows), "unique_end_months": len({x["to"] for x in windows}),
           "max_disjoint_windows": len(disjoint(x["to"] for x in windows)),
           "anchored_years": sum(x["anchored"] for x in windows)}
    for criterion in ["gain", "factor"]:
        hits = [x for x in windows if x[criterion + "_met"]]
        ends = sorted({x["to"] for x in hits})
        out[criterion] = {
            "hits": len(hits), "distinct_end_months": len(ends), "ends": ends,
            "maximum_disjoint": disjoint(ends), "anchored_hits": sum(x["anchored"] for x in hits),
            "hits_without_strongest_month": sum(x[criterion + "_omission_met"] for x in hits),
            "next_year_observed": sum(x[criterion + "_next"] is not None for x in hits),
            "next_year_also_met": sum(x[criterion + "_next"] is True for x in hits),
        }
    return out


def analyze(key, dates, balances, check):
    n = len(dates)
    assert n >= 28 and all(v.is_finite() and v > 0 for v in balances)
    assert all(month_id(b) == month_id(a) + 1 for a, b in zip(dates, dates[1:]))
    d, v = ["opening"] + dates, [START] + balances
    all_months = period(d, v, 0, n)
    assert (all_months["losing"], all_months["at_least_4000"]) == check[:2]
    assert D(all_months["drawdown_pct"]) <= check[2] + D(".01")
    first = next((k for k in range(1, n + 1) if v[k] >= GOAL), None)
    below = [k for k in range(first + 1, n + 1) if v[k] < GOAL] if first else []
    windows = []
    for i in range(n - 11):
        j = i + 12
        gain, factor = v[j] - v[i], v[j] / v[i]
        changes = {k: v[k] - v[k - 1] for k in range(i + 1, j + 1)}
        factors = {k: v[k] / v[k - 1] for k in changes}
        best, strongest = max(changes, key=changes.get), max(factors, key=factors.get)
        without_gain, without_factor = gain - changes[best], factor / factors[strongest]
        windows.append({
            "from": d[i + 1], "to": d[j], "anchored": i % 12 == 0,
            "opening": usd(v[i]), "ending": usd(v[j]), "gain": usd(gain),
            "factor": format(factor, ".6f"), "gain_met": gain >= TARGET * 12,
            "factor_met": factor >= MULTIPLE, "best_gain_month": d[best],
            "gain_without_best": usd(without_gain), "gain_omission_met": without_gain >= TARGET * 12,
            "best_factor_month": d[strongest], "factor_without_best": format(without_factor, ".6f"),
            "factor_omission_met": without_factor >= MULTIPLE,
            "gain_next": (v[j + 12] - v[j] >= TARGET * 12) if j + 12 <= n else None,
            "factor_next": (v[j + 12] / v[j] >= MULTIPLE) if j + 12 <= n else None,
            "next_net": usd(v[j + 12] - v[j]) if j + 12 <= n else None,
            "next_factor": format(v[j + 12] / v[j], ".6f") if j + 12 <= n else None,
        })
    best_gain = max(range(n - 11), key=lambda i: v[i + 12] - v[i])
    best_factor = max(range(n - 11), key=lambda i: v[i + 12] / v[i])
    return {
        "source_daily_drawdown_pct": usd(check[2]), "all": all_months,
        "first12": period(d, v, 0, 12), "later": period(d, v, 12, n),
        "first16": period(d, v, 0, 16), "next12": period(d, v, 16, 28),
        "incomplete_final_year": period(d, v, n - n % 12, n) if n % 12 else None,
        "first_88000_month": d[first] if first else None, "first_88000_elapsed": first,
        "first_88000_balance": usd(v[first]) if first else None,
        "later_months_below_88000": len(below) if first else None,
        "first_reversal": d[below[0]] if below else None,
        "m12_met": v[12] >= GOAL, "m16_met": v[16] >= START + 16 * TARGET,
        "m28_met": v[28] >= START + 28 * TARGET,
        "above_pace_months": [d[k] for k in range(1, n + 1) if v[k] >= START + k * TARGET],
        "overall_met": v[n] >= START + n * TARGET, "later_met": v[n] - v[12] >= (n - 12) * TARGET,
        "rolling": overlap(windows), "best_gain": windows[best_gain], "best_factor": windows[best_factor],
    }, windows


def result():
    paths, stopped, groups = {}, {}, defaultdict(list)
    for fields, dates, balances, check in source_paths():
        name = "/".join(fields)
        assert name not in paths and name not in stopped
        if not dates:
            stopped[name] = check
            continue
        paths[name], windows = analyze(name, dates, balances, check)
        sector, span, rule, cost = fields
        if rule.lower() == "cash":
            continue
        for group in ["all_invested", sector, sector + "/" + span + "/" + cost]:
            groups[group].extend(windows)
    counts = {"cash": sum("/cash/" in x.lower() for x in paths),
              "completed": len(paths), "withheld": len(stopped),
              "first12": sum(x["m12_met"] for x in paths.values()),
              "overall": sum(x["overall_met"] for x in paths.values()),
              "subsequent": sum(x["later_met"] for x in paths.values())}
    assert counts == json.loads((ROOT / "operator/roadmap/Income.json").read_bytes())["counts"]
    return {
        "historical_only": True, "orders": 0, "source_sha256": PINS,
        "study_sha256": {name: digest(HERE / name) for name in ["Plan.md", "distribution.py"]},
        "counts": counts, "reached_88000": sum(x["first_88000_month"] is not None for x in paths.values()),
        "met_month_16": [name for name, x in paths.items() if x["m16_met"]],
        "met_month_28": [name for name, x in paths.items() if x["m28_met"]],
        "withheld": stopped, "group_windows": {k: overlap(g) for k, g in groups.items()}, "paths": paths,
    }


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    data = json.dumps(result(), indent=2, sort_keys=True) + "\n"
    output = HERE / "Distribution.json"
    if sys.argv[1:] == ["--write"]:
        with output.open("x", encoding="utf-8", newline="\n") as f:
            f.write(data)
    else:
        assert not sys.argv[1:] and output.read_text(encoding="utf-8") == data
    print("Verified", digest(output))
