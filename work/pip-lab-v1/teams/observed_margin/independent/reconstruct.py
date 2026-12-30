"""Retain exact fractions through the 16-month threshold and stress tests."""
from csv import DictWriter
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
from json import dumps
from pathlib import Path


HERE = Path(__file__).resolve().parent
INPUTS = ["Scope.md", "reconstruct.py", "../Plan.md", "../../margin_lab/Plan.md",
          "../../margin_lab/ScreenPlan.md"]


def operations(actions, fewer, missing=0, seconds=90, reduction=F(3), resale=F(1)):
    """Cash flows on the original sales and on separate return and resale dates."""
    packing = "P" in actions
    check = "F" in actions
    grade = "R" in actions
    if not check:
        assert not fewer and not missing
    # Month 1 has unchanged trading. Prior cohorts identical in both arms net out.
    due_refund = 0
    due_recovery = 0
    records = []
    for month in range(1, 17):
        active = month > 1
        sales = 1000 - missing * active
        packed = F(35, 100) * sales if packing and active else 0
        graded = F(3, 5) * due_refund if grade and month >= 3 else 0
        received = (60 - 22 - 9 - 2) * sales
        received += (reduction - F(30, 100) - F(12, 100)) * packed
        received -= (60 + 8) * due_refund
        received += (due_refund - graded) * 6
        received += due_recovery * (resale * (36 - 9 - 2 - 3 - 2) + (1 - resale) * 6)
        if active:
            received -= check * 65 + packing * 45 + grade * 60
            fixed = check * 3 + packing * 2 + grade * 2
            hours = fixed + check * F(150 * seconds, 3600) + packed / F(120) + graded / F(20)
        else:
            received -= check * 180 + packing * 250 + grade * 300
            hours = F(check * 12 + packing * 8 + grade * 6)
        records.append((received, hours))
        due_refund = 120 - fewer * active
        due_recovery = graded
        assert 0 <= due_refund <= sales
    return records


CONTROL = operations("", 0)


def calculate(actions, fewer, **assumptions):
    actual = operations(actions, fewer, **assumptions)
    values = []
    for (a, h), (b, _) in zip(actual, CONTROL, strict=True):
        values.append((a - b, h, a - b - 40 * h))
    cash, hours, net = zip(*values, strict=True)
    first = sum(net[:12])
    later = min(net[12:])
    assert net[3:] == (later,) * 13
    stats = dict(fewer=fewer, year_cash=sum(cash[:12]), year_hours=sum(hours[:12]),
                 year_net=first, later_cash=cash[-1], later_hours=hours[-1],
                 later_net=later, peak_hours=max(hours), worst=min(net),
                 losses=sum(x < 0 for x in net), hits=sum(x >= 4000 for x in net),
                 pass_year=first >= 48000, pass_later=later >= 4000,
                 pass_both=first >= 48000 and later >= 4000 and max(hours) <= 40)
    return stats, values


def rounded(x):
    if isinstance(x, F):
        return round(float(x), 9)
    return x


def numeric(row):
    return {k: rounded(v) for k, v in row.items()}


def write_rows(filename, rows):
    with (HERE / filename).open("w", encoding="utf-8", newline="") as out:
        dst = DictWriter(out, fieldnames=rows[0])
        dst.writeheader()
        dst.writerows(rows)


def changes(p, q, r, s):
    """Conversions p→q and returns r→s in percentage points, per 1,000 original orders."""
    same_exposure_orders = 1000 * q / p
    order_change = same_exposure_orders - 1000
    refund_change = same_exposure_orders * s / 100 - 10 * r
    return dict(orders=order_change, refunds=refund_change, kept=order_change - refund_change)


def conditional(label, figures):
    input_levels = tuple(F(x) for x in figures)
    stats = {"original_levels_percent": figures, "change": numeric(changes(*input_levels))}
    for tolerance in ("0.05", "0.5") if label == "smaller" else ("0.05",):
        corners = [[x - F("0.05"), x + F("0.05")] for x in input_levels]
        corners[-1] = [input_levels[-1] - F(tolerance), input_levels[-1] + F(tolerance)]
        bounds = [changes(*edge) for edge in product(*corners)]
        stats["rounding_last_rate_half_width_" + tolerance] = {
            field: [rounded(op(rec[field] for rec in bounds)) for op in (min, max)]
            for field in ("orders", "refunds", "kept")
        }
    return stats


def audit():
    results = {"sha256": {name: sha256((HERE / name).read_bytes()).hexdigest() for name in INPUTS}}
    results["variants"] = {}
    rows = []
    months = []
    stress = {
        "F": ("F", {}), "PF": ("PF", {}), "PFR": ("PFR", {}),
        "one_lost": ("PFR", dict(missing=1)), "two_lost": ("PFR", dict(missing=2)),
        "all_73_lost": ("PFR", dict(missing=73)), "five_minutes": ("PFR", dict(seconds=300)),
        "less_packing": ("PFR", dict(reduction=F("2.9"))),
        "weaker_resale": ("PFR", dict(resale=F("0.89"))),
    }
    for name, (actions, params) in stress.items():
        data = [calculate(actions, fewer, **params) for fewer in range(121)]
        series = [s for s, _ in data]
        rows.extend({"variant": name, **numeric(s)} for s in series)
        gates = {field: next((s["fewer"] for s in series if s[field]), None)
                 for field in ("pass_year", "pass_later", "pass_both")}
        points = {73}
        for gate, at in gates.items():
            if at is not None:
                assert series[at][gate] and not series[at - 1][gate]
                points.update((at, at - 1))
        results["variants"][name] = {
            "thresholds": gates, "key_values": {num: numeric(series[num]) for num in sorted(points)}}
        for fewer in sorted(points):
            for month, (cash, hours, net) in enumerate(data[fewer][1], 1):
                months.append(numeric(dict(variant=name, fewer=fewer, month=month,
                                           cash=cash, hours=hours, net=net)))
    write_rows("Grid.csv", rows)
    write_rows("Months.csv", months)
    combined = calculate("PFR", 73)[0]["year_net"]
    extra = (combined - 48000) / 11 / 40 * 3600 / 150
    assert calculate("PFR", 73, seconds=90 + extra)[0]["year_net"] == 48000
    assert calculate("PFR", 73, seconds=91 + extra)[0]["year_net"] < 48000
    results["max_seconds_at_73"] = rounded(extra + 90)
    results["conditional_only"] = {
        "smaller": conditional("smaller", ["10.3", "9.7", "52.6", "53"]),
        "larger": conditional("larger", ["8.5", "9.1", "59.5", "57.1"]),
    }
    results["row_counts"] = {"Grid.csv": len(rows), "Months.csv": len(months)}
    (HERE / "Audit.json").write_text(dumps(results, indent=2) + "\n", encoding="utf-8")
    for key, val in results["variants"].items():
        print(key, val["thresholds"], val["key_values"][73]["year_net"])
    print(results["conditional_only"])
    print("Maximum seconds", results["max_seconds_at_73"])
    print(results["row_counts"])


if __name__ == "__main__":
    audit()
