"""PIP-265 independent check. Read-only unless --save creates a new receipt."""
from collections import defaultdict
from csv import DictReader
from datetime import date
from decimal import Decimal as D, getcontext
from hashlib import sha256
from pathlib import Path
import json
import sys

getcontext().prec = 42
HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
PRICES = STUDY.parents[1] / "multi_asset"
SOURCE = PRICES / "Adjusted.csv"
PASSIVE = PRICES / "results" / "Months.csv"
T = D("40000")
TARGET = D(4000)
RATES = {"standard": D("0.0005"), "stress": D("0.002")}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        yield from DictReader(f)


def history():
    assert digest(SOURCE) == "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
    assert digest(PASSIVE) == "2f82ec430d1dfe687d6a0dc44aab4047151c79c7cc25fdb2b6e972624a30545b"
    dates = defaultdict(list)
    prior = date.min
    for row in read_rows(SOURCE):
        d = date.fromisoformat(row["Date"])
        assert d > prior and d.weekday() < 5
        prior = d
        if date(2016, 1, 1) <= d < date(2026, 7, 1):
            v = D(row["SPY"])
            assert v.is_finite() and v > 0
            dates[row["Date"][:7]].append((d, v))
    assert len(dates) == 126 and min(map(len, dates.values())) >= 18
    return dict(dates)


def converted(principal, ratio, cost):
    # One fully funded initial buy at a fixed $1 plus variable fee.
    # Convert to end value after the variable part of the sale fee.
    # If there are multiple lots, charge $1 for one combined exit later.
    rate = RATES[cost]
    return (principal - 1) * (1 - rate) / (1 + rate) * ratio


def controls(dates):
    first = dates["2016-01"][0][1]
    controls_seen = set()
    for item in read_rows(PASSIVE):
        cost, m = item["cost"], item["month"]
        if cost in RATES and item["strategy"] == "spy" and item["mode"] == "retain":
            x = converted(T, dates[m][-1][1] / first, cost) - 1
            assert abs(x - D(item["closing"])) < D("1e-8")
            assert (cost, m) not in controls_seen
            controls_seen.add((cost, m))
    assert len(controls_seen) == len(dates) * len(RATES)
    return len(controls_seen)


# Dollar and ownership parameters derived directly from the protocol.
# Principal, retained dollars per valuation multiple (before preferences),
# private preference in multiples, share of marginal gross profit kept.
TERMS = {
    "clean": (D(400), D(400), D(0), D(1)),
    "friction": (D(392), D(196), D(1), D("0.80")),
    "stress": (D(380), D(95), D(2), D("0.75")),
}
BASKET = D(4000)
PERIODS = {"all": slice(None), "early": slice(0, 60), "late": slice(60, 120)}
PAYOUTS = ((0, 0), (1, 1), (1, 10), (1, 100), (1, 1000), (10, 10))


def cash_per_check(case, multiple):
    base, retained, threshold, kept = TERMS[case]
    entitled = max(D(0), retained * (multiple - threshold))
    return min(base, entitled) + kept * max(D(0), entitled - base)


def liquidations(dates, calendar, case, exit_month, cash, reinvest, months=None):
    # Each initial dollar lot's sale value via price ratios, independently
    # of the main ledger. No units, averaging of paths or monthly rounding.
    subset = list(dates.values())[PERIODS[calendar]][:months]
    rate_key = "stress" if case == "stress" else "standard"
    p0 = subset[0][0][1]
    orig = T - BASKET
    previous = orig
    for m, market in enumerate(subset, 1):
        mark = market[-1][1]
        original = converted(orig, mark / p0, rate_key) - 1
        spy = converted(T, mark / p0, rate_key) - 1
        collection = cash if exit_month == m else D(0)
        if m > exit_month and reinvest and cash > 0:
            assert cash > 1
            later = converted(cash, mark / subset[exit_month][0][1], rate_key)
        elif m >= exit_month:
            later = cash
        else:
            later = D(0)
        liquid = original + later
        # The zero-cost movement between private proceeds and SPY is internal.
        # Deduct the unresolved cost once, only on full resolution, even under
        # a write-off. No private position's fair value enters this calculation.
        result = liquid - previous - (BASKET if m == exit_month else 0)
        yield m, liquid, spy, result, collection
        previous = liquid


def scenarios(dates):
    for calendar in PERIODS:
        for case in TERMS:
            for mode in ("cash", "reinvest"):
                for e in ([60, 84, 120, 144] if calendar == "all" else [60]):
                    for wins, g in PAYOUTS:
                        receipt = wins * cash_per_check(case, g)
                        series = list(liquidations(dates, calendar, case, e, receipt, mode == "reinvest"))
                        _, terminal, spy, _, _ = series[-1]
                        private_open = 10 * int(e > len(series))
                        failed = (10 if receipt == 0 else 10 - wins) if private_open == 0 else 0
                        deltas = [r[3] for r in series]
                        realized = sum(r[4] for r in series)
                        assert abs(sum(deltas) - (terminal - T + private_open * 400)) < D("1e-30")
                        assert sum(r[4] for r in series if r[0] < e) == 0
                        assert realized == (0 if private_open else receipt)
                        checks = max(0, int((terminal - T) // TARGET))
                        rate = RATES["stress" if case == "stress" else "standard"]
                        base, retained, threshold, kept = TERMS[case]
                        entry_charges = BASKET - 10 * base
                        gross = wins * max(D(0), retained * (g - threshold))
                        carry = gross - realized if not private_open else D(0)
                        second = realized > 0 and mode == "reinvest" and e < len(series)
                        spent = T - BASKET + (realized if second else 0)
                        # Recover gross investment and terminal market value from
                        # cash debits and after-cost credits to audit commissions.
                        bought = (spent - 1 - int(second)) / (1 + rate)
                        sold = (terminal + 1 - (0 if second else realized)) / (1 - rate)
                        fees = (bought + sold) * rate + 2 + int(second)
                        expected = {
                            "received": realized,
                            "total_terminal": terminal,
                            "vs_spy": terminal - spy,
                            "net_gain": None if private_open else sum(deltas),
                            "private_open": private_open,
                            "failed": failed,
                            "negative_months": sum(v < 0 for v in deltas),
                            "worst": min(deltas),
                            "months_4k": sum(v >= TARGET for v in deltas),
                            "receipt_months": int(realized > 0),
                            "checks": checks,
                            "spy_costs": fees,
                            "entry_charges": entry_charges,
                            "carry": carry,
                        }
                        for n in (12, 16, 60, 84, 120, 126):
                            if n <= len(series):
                                _, value, passive, *_ = series[n - 1]
                                expected[f"liquid_{n}"] = value
                                expected[f"vs_spy_{n}"] = value - passive
                            else:
                                expected[f"liquid_{n}"] = expected[f"vs_spy_{n}"] = None
                        yield (calendar, case, mode, e, wins, g), expected, series


def hurdle(dates, case, exit_month, end_month, target):
    # Independent root search, including both pieces of the carry function.
    # Hurdles here require larger receipts than the $1 SPY entry charge.
    cost = "stress" if case == "stress" else "standard"
    sessions = list(dates.values())
    price = sessions[end_month - 1][-1][1]
    ratio = price / sessions[0][0][1]
    initial = converted(T - BASKET, ratio, cost) - 1
    required = {
        "spy": converted(T, ratio, cost) - 1,
        "average": T + TARGET * end_month,
        "capital4": D(1_200_000),
        "capital3": D(1_600_000),
    }[target]
    reinvest = end_month > exit_month
    assert required - initial > 1
    subsequent = price / sessions[exit_month][0][1] if reinvest else D(1)

    def terminal(multiple):
        receipt = cash_per_check(case, multiple)
        if reinvest and receipt > 1:
            return initial + converted(receipt, subsequent, cost)
        return initial + receipt

    lo, hi = D(0), D(100000)
    assert terminal(lo) < required <= terminal(hi)
    for _ in range(95):
        mid = (lo + hi) / 2
        if terminal(mid) >= required:
            hi = mid
        else:
            lo = mid
    assert terminal(lo) < required <= terminal(hi)
    assert terminal(hi) - required < D("1e-16")
    return {"required_G": hi, "required_receipt": cash_per_check(case, hi), "goal": required}


def hurdles(dates):
    for case in TERMS:
        for e in (12, 16, 60, 84, 120):
            for end in ([e, 126] if e >= 60 else [e]):
                for target in ("spy", "average", "capital4", "capital3"):
                    yield (case, e, end, target), hurdle(dates, case, e, end, target)


def benchmarks(dates):
    for calendar, span in PERIODS.items():
        sessions = list(dates.values())[span]
        for control in ("cash", "spy_standard", "spy_stress"):
            values = [T]
            fees = D(0)
            for market in sessions:
                if control == "cash":
                    values.append(T)
                else:
                    rate = control[4:]
                    r = RATES[rate]
                    ratio = market[-1][1] / sessions[0][0][1]
                    values.append(converted(T, ratio, rate) - 1)
                    fees = 2 + (T - 1) / (1 + r) * (1 + ratio) * r
            diff = [b - a for a, b in zip(values, values[1:])]
            yield (calendar, control), {
                "months":len(diff), "total_terminal":values[-1],
                "net_gain":sum(diff), "negative_months":sum(d < 0 for d in diff),
                "worst":min(diff), "months_4k":sum(d >= TARGET for d in diff),
                "checks":max(0, int(sum(diff) // TARGET)), "spy_costs":fees,
            }


EXAMPLE = ("all", "friction", "reinvest", 84, 1, 100)


def ledger(dates, example):
    rate = RATES["standard"]
    opening, spy_open, invested, initial_costs = T - BASKET, T, 0, 0
    sessions = list(dates.values())
    for m, liquid, spy, delta, paid in example:
        contribution = {1: T - BASKET, 85: example[83][4]}.get(m, 0)
        gross = (contribution - 1) / (1 + rate) if contribution else 0
        invested += contribution
        initial_costs += contribution - gross
        hypothetical_sale = (liquid - paid + 1) / (1 - rate)
        total_fees = initial_costs + 1 + hypothetical_sale * rate
        assert abs((invested - initial_costs) - ((T - BASKET - 1) / (1 + rate)
                   + ((example[83][4] - 1) / (1 + rate) if m >= 85 else 0))) < D("1e-30")
        yield (m,), {
            "close":sessions[m - 1][-1][0].isoformat(), "open_liquid":opening,
            "buy_gross":gross, "cash":paid, "private_open":int(m < 84) * 10,
            "private_receipt":paid, "private_gain_recognized":paid - (BASKET if m == 84 else 0),
            "spy_change":liquid - paid - opening, "recognized_change":delta, "liquid":liquid,
            "cost_if_sold":total_fees, "spy_control":spy, "spy_control_change":spy - spy_open,
            "gap_to_control":liquid - spy,
        }
        opening, spy_open = liquid, spy


def check_headlines(cases, thresholds, baseline):
    file = STUDY / "Summary.json"
    s = json.loads(file.read_text(encoding="utf-8"), parse_float=D)
    assert s["id"] == "PIP-265" and s["version"] == 1
    assert s["opening"] == s["cash"] == T and s["liquid_budget"] == T - BASKET
    assert s["startup_count"] == 10 and s["per_startup_budget"] == 400
    assert s["cumulative_goal"] == T + 126 * TARGET
    assert s["spy"] == round(baseline["all", "spy_standard"]["total_terminal"], 2)
    assert s["months_with_positive_private_receipts"] == cases[EXAMPLE]["receipt_months"]
    assert s["no_real_startup_prices"] and s["empirical_startup_trials"] == s["orders"] == 0
    assert s["counts"] == dict(conditional_rows=216, hurdles=96, controls=9, ledger=126)
    lookup = {
        "one_100": EXAMPLE,
        "no_winner": ("all", "friction", "reinvest", 84, 0, 0),
        "one_100_hold_cash": ("all", "friction", "cash", 84, 1, 100),
        "one_100_stress": ("all", "stress", "reinvest", 84, 1, 100),
        "one_1000": ("all", "friction", "reinvest", 84, 1, 1000),
        "exit_after_end_liquid_only": ("all", "friction", "reinvest", 144, 1, 100),
    }
    for label, key in lookup.items():
        expected = {k:round(cases[key][k], 2)
                    for k in ("received", "total_terminal", "vs_spy", "private_open", "checks")}
        assert s[label] == expected
    assert s["one_survivor_required_G_for_month_84_exit_reinvested_to_126"] == {
        target:round(thresholds["friction", 84, 126, target]["required_G"], 4)
        for target in ("spy", "average", "capital4", "capital3")}
    return {"scenarios":len(lookup), "hurdles":4, "sha256":digest(file)}


def verify_table(name, dataset, columns):
    raw_rows = list(read_rows(STUDY / name))
    assert len(raw_rows) == len(dataset), (name, len(raw_rows), len(dataset))
    bykey = {tuple(map(str, k)): item for k, item in dataset.items()}
    error = D(0)
    checked = 0
    missing = 0
    for row in raw_rows:
        key = tuple(row[c] for c in columns)
        expected = bykey.pop(key)
        for name_field, predicted in expected.items():
            actual = row[name_field]
            if predicted is None:
                assert actual == "", (key, name_field, actual)
                missing += 1
            elif isinstance(predicted, str):
                assert actual == predicted, (key, name_field, actual, predicted)
            else:
                diff = abs(D(actual) - predicted)
                assert diff <= D("0.0000001"), (key, name_field, actual, predicted, diff)
                error = max(error, diff)
            checked += 1
    assert not bykey
    return dict(rows=len(raw_rows), compared_fields=checked, expected_blanks=missing,
                worst_absolute_error=float(error), sha256=digest(STUDY / name))


def run():
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise RuntimeError("Run with unoptimized Python 3.12")
    protocol = digest(STUDY / "Plan.md")
    assert protocol == "f76b24faf08fccf56d4f710fd36724561ac64ef6749bfcca3ec9b8ef8c493042"
    dates = history()
    count = controls(dates)
    cases, series = {}, {}
    for key, row, path in scenarios(dates):
        assert key not in cases
        cases[key], series[key] = row, path
    thresholds = dict(hurdles(dates))
    assert len(cases) == 216 and len(thresholds) == 96
    # Every beyond-horizon branch at fixed costs must be indistinguishable.
    delayed = [s for key, s in cases.items() if key[3] == 144]
    assert len(delayed) == 36
    assert all(s["private_open"] == 10 and s["net_gain"] is None and
               s["failed"] == 0 and s["received"] == 0 and s["carry"] == 0 for s in delayed)
    assert len({s["total_terminal"] for s in delayed}) == 2
    assert len({s["total_terminal"] for key, s in cases.items()
                if key[0] == "all" and key[2] == "cash" and
                key[1] == "friction" and key[3] < 126 and key[5] == 100}) == 1
    assert all(s["receipt_months"] <= 1 for s in cases.values())
    summary = {
        "study": "PIP-265",
        "source_sha256": digest(SOURCE),
        "pip241_months_sha256": digest(PASSIVE),
        "plan_sha256": protocol,
        "checker_sha256": digest(Path(__file__)),
        "spy_calendar_sessions": sum(map(len, dates.values())),
        "pip241_monthly_matches": count,
        "model_months_checked_for_conservation": sum(map(len, series.values())),
        "unresolved_scenarios": len(delayed),
        "hurdle_bisections_per_target": 95,
        "tables": {},
    }
    tables = summary["tables"]
    tables["Scenarios.csv"] = verify_table("Scenarios.csv", cases,
        ["calendar", "case", "mode", "exit_month", "winners", "G"])
    tables["Hurdles.csv"] = verify_table("Hurdles.csv", thresholds,
        ["case", "exit_month", "end_month", "target"])
    baseline = dict(benchmarks(dates))
    tables["Controls.csv"] = verify_table("Controls.csv", baseline, ["calendar", "control"])
    tables["Months.csv"] = verify_table("Months.csv", dict(ledger(dates, series[EXAMPLE])), ["month"])
    summary["headlines"] = check_headlines(cases, thresholds, baseline)
    receipt = json.loads((STUDY / "Receipt.json").read_text(encoding="utf-8"))
    for filename, expected in receipt["sha256"].items():
        assert digest(STUDY / filename) == expected
    summary["lead_files_checked"] = len(receipt["sha256"])
    return summary


if __name__ == "__main__":
    report = run()
    output = HERE / "Check.json"
    rendered = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if sys.argv[1:] == ["--save"]:
        with output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(rendered)
    elif sys.argv[1:] != []:
        raise ValueError("Only --save (initial receipt) or no arguments (verify) accepted")
    if output.exists():
        assert output.read_text(encoding="utf-8") == rendered
    print(rendered)
