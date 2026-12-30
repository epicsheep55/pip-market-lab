"""Compare the independent PIP-282 replay with each lead table by unique case and month."""
from collections import Counter
import csv
import json
import sys
from market import D, HERE, digest
from rebuild import rebuild, seal, KEY, write_csv
from columns import extended

REQUIRED = {
    "Accounts": """gain fees final_cash allocated released pending spending_phase_gain full_available
        available_shortfall drawdown first_12_gain first_16_gain max_below_principal""",
    "Months": """n month opening closing deposit earned supplied external_spent gain allocated released
        release_day pending gap_available paid fees turnover buys sales full_sales drawdown peak_principal_gap""",
    "BreakEven": """n month allocation break_even_ratio actual_ratio partial_advantage""",
    "Pairs": "gain_difference fees_saved bill_count_difference shortfall_reduction",
    "Thresholds": "intervals lower_bp median_bp upper_bp",
    "Blocks": "basis start end gain",
}
DATES = set("""start fund cost scenario policy month release_day end best_rolling_end worst_rolling_end
    worst_month first_short omission_start omission_end start_day end_day release_from buy_date sale_date
    idle_from idle_to best_rolling_start drawdown_high drawdown_low max_gap_date first_release last_release
    first_short_after_start min_daily_day next_fourth basis worst_fourth best_fourth omitted_from omitted_to""".split())
EXACT = set("""contribution n months spending buys sales full_sales hits_48k months_4k losing_months
    spending_months full_available full_allocations partial_allocations zero_allocations full_from_current
    holding_days earned deposit supplied external_spent spend_months_below spending_negative held_sessions
    idle_sessions awaiting_reentry_sessions full_bills partial_bills bill_count_difference
    additional_holding_sessions intervals partial_better full_better tied""".split())
RATIOS = {"drawdown", "break_even_ratio", "actual_ratio", "full_drawdown", "partial_drawdown",
          "drawdown_reduction", "lower_bp", "median_bp", "upper_bp", "worst_move", "best_move"}
MONEY = D("1e-5")
RATIO = D("1e-9")
IDENTIFIERS = dict(Accounts=KEY, Months=(*KEY, "n"), BreakEven=(*KEY, "n"),
                   Pairs=KEY[:-1], Thresholds=KEY[:-1], Blocks=("fund", "contribution", "basis"))


def unique_id(group, row):
    names = IDENTIFIERS[group]
    return tuple(str(row[k]) for k in names)


def check(group, expected):
    path = HERE.parent / (group + ".csv")
    initial = digest(path)
    lookup = {unique_id(group, row): row for row in expected}
    assert len(expected) == len(lookup)
    errors, missing, seen = Counter(), [], set()
    maxima = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        data = csv.DictReader(stream)
        header = data.fieldnames
        assert len(header) == len(set(header))
        assert (set(REQUIRED[group].split()) | set(IDENTIFIERS[group])) <= set(header)
        fields = [k for k in header if k in expected[0]]
        assert fields == header
        for row in data:
            key = unique_id(group, row)
            assert key not in seen and key in lookup and None not in row, key
            seen.add(key)
            calculated = lookup[key]
            for field in fields:
                a, b = row[field], calculated[field]
                if field in DATES or (field == "target" and group == "Months") or b == "" or a == "":
                    match = a == str(b)
                else:
                    x, y = D(a), D(b)
                    assert x.is_finite() and y.is_finite()
                    deviation = abs(x - y)
                    maxima[field] = max(maxima.get(field, D(0)), deviation)
                    tolerance = D(0) if field in EXACT else RATIO if field in RATIOS else MONEY
                    match = deviation <= tolerance
                if not match:
                    errors[field] += 1
                    if len(missing) < 200:
                        missing.append(dict(key=key, field=field, observed=a, rebuilt=str(b)))
    assert seen == set(lookup)
    assert digest(path) == initial
    return {
        "lead_sha256": initial, "rows": len(seen), "fields_per_row": len(fields),
        "checks": len(seen) * len(fields), "compared": fields, "excluded": sorted(set(header) - set(fields)),
        "max_absolute_error": maxima, "mismatches": dict(errors), "examples": missing,
    }


def main():
    seal()
    receipt = json.loads((HERE / "Rebuilt.json").read_text())
    assert all(digest(HERE / f) == h for f, h in receipt["hashes"].items())
    accounts, monthly, breaks = rebuild()
    tables = {
        "Accounts": list(accounts.values()),
        "Months": [entry for history in monthly.values() for entry in history],
        "BreakEven": breaks,
        **extended(accounts, monthly, breaks),
    }
    comparison = {name: check(name, rows) for name, rows in tables.items()}
    bridge = []
    for k, a in accounts.items():
        spend = monthly[k][60:]
        loss = max(D(0), -a["spending_phase_gain"])
        balance_used = max(D(0), a["start_spending_cash"] - a["final_cash"])
        assert abs(a["opening_wealth_used"] + loss - balance_used) < D("1e-30")
        bridge.append(dict(**dict(zip(KEY, k)), first_short_receipt=next(
            (m["month"] for m in spend if m["gap_available"] > 0), ""),
            first_short_allocation=a["first_short"], spending_gain=a["spending_phase_gain"],
            earmarked=a["allocated"], came_from_prior_gains=a["opening_wealth_used"],
            phase_loss=loss, net_decline_in_balance=balance_used, final_cash=a["final_cash"]))
    write_csv("Spending.csv", bridge)
    ties = [r["_tie"] for r in tables["Months"] if "_tie" in r]
    write_csv("TiedDays.csv", ties)
    initial = json.loads((HERE / "original_comparison" / "Discrepancy.json").read_text())
    assert initial["checks"] == sum(c["checks"] for c in comparison.values())
    assert initial["tables"]["Months"]["lead_sha256"] != comparison["Months"]["lead_sha256"]
    result = {
        "version": sys.version.split()[0],
        "money_tolerance": MONEY, "ratio_tolerance": RATIO,
        "counts_and_dates_exact": True, "recomputed_market_history": True,
        "sha256": {f: digest(HERE / f) for f in ("compare.py", "columns.py", "Rebuilt.json", "Challenge.json",
                                              "TiedDays.csv", "Spending.csv", "original_comparison/Discrepancy.json")},
        "tie_count": len(ties),
        "largest_chained_tie_error": max(D(t["absolute_residual"]) for t in ties),
        "checks": sum(r["checks"] for r in comparison.values()),
        "differences": sum(sum(r["mismatches"].values()) for r in comparison.values()),
        "tables": comparison,
    }
    output = HERE / ("RevisionDiscrepancy.json" if result["differences"] else "Agreement.json")
    message = json.dumps(result, indent=2, default=str) + "\n"
    if output.exists() and output.read_text(encoding="utf-8") != message:
        raise ValueError("Preserve prior comparison results before writing another release")
    output.write_text(message, encoding="utf-8")
    print(output.name, result["checks"], result["differences"])
    for name, details in comparison.items():
        print(name, "fields", details["fields_per_row"], "excluded", details["excluded"],
              "differing", details["mismatches"])
        if details["examples"]:
            print(details["examples"][:4])
    assert not result["differences"]


if __name__ == "__main__":
    main()
