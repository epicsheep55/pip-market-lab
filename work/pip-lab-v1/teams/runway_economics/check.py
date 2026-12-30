"""PIP-283. Synthetic, offline, no external inputs. Python 3.12."""

import csv
import hashlib
import io
import json
import sys
from collections import Counter
from decimal import Decimal, localcontext
from fractions import Fraction as F
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
UPSTREAM = HERE.parent.parent / "runways" / "Plan.md"
FREEZE = HERE / "Freeze.json"
SOURCE = {"Plan.md": HERE / "Plan.md", "check.py": HERE / "check.py", "../../runways/Plan.md": UPSTREAM}
YEARS, BILL, SUPPLIED, SWITCH = 10, 400_000, 22_000_000, 30_600_000  # cents
RATE = F(51, 50)
LABOR = 5_000 * F(7, 10)  # cents per total hour


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def table(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode("ascii")


def cents_display(cents, places=2):
    c = F(cents)
    with localcontext() as ctx:
        ctx.prec = 45
        return format(Decimal(c.numerator) / Decimal(c.denominator) / 100, f".{places}f")


def ceildiv(a, b):
    return -(-a // b)


def annual(d, start=SWITCH, gross=RATE, first_half=F(1)):
    """The annual rule intentionally ignores the midyear mark."""
    v, ok, rows = F(start), True, []
    for year in range(1, YEARS + 1):
        post = v - 12 * d
        mid = post * first_half
        close = mid * (gross / first_half)
        formula = start * gross**year - 12 * d * sum(gross**j for j in range(1, year + 1))
        assert close == formula
        ok &= post >= SUPPLIED and close >= SUPPLIED
        rows.append(dict(year=year, open_usd=cents_display(v), post_draw_usd=cents_display(post),
                         midyear_usd=cents_display(mid), midyear_below_supplied=mid < SUPPLIED,
                         close_usd=cents_display(close, 8), gain_usd=cents_display(close-post, 8)))
        v = close
    return ok and v >= start, v, rows


def both(start, gross):
    if not annual(0, start, gross)[0]:
        return None
    low, high = 0, start // 12 + 1
    while high - low > 1:
        mid = (low + high) // 2
        if annual(mid, start, gross)[0]:
            low = mid
        else:
            high = mid
    return low


def case(tag, off, hours, d):
    """All monthly cash flows are whole cents, deadlines never backfilled."""
    assert LABOR.denominator == 1
    cap = int(LABOR) * hours
    work_months = 12 - len(off)
    income_year = work_months * cap
    cum_cash = paid = missed = missed_count = earned = 0
    first_year_need = year_gap = 0
    first_miss = None
    all_rows = []
    case_name = tag + ("-" + "-".join(f"{m:02}" for m in off) if off else "")
    for i in range(1, 12*YEARS + 1):
        y, m = divmod(i-1, 12)
        y += 1
        m += 1
        release = 12*d if m == 1 else 0
        h = 0 if m in off else hours
        receipt = h * int(LABOR)
        opening = cum_cash
        earned += receipt
        cum_cash += release + receipt
        p = min(BILL, cum_cash)
        cum_cash -= p
        lost = BILL - p
        paid += p
        missed += lost
        missed_count += bool(lost)
        if lost and first_miss is None:
            first_miss = i
        assert 12*d*y + earned == cum_cash + paid
        assert BILL*i == paid + missed
        # Independent cumulative reconstruction, without using paid/settled cash.
        expected_earnings = (y-1)*income_year + cap*(m - sum(b <= m for b in off))
        assert earned == expected_earnings
        if y == 1:
            first_year_need = max(first_year_need, m*BILL - expected_earnings)
        current_deficit = i*BILL - y*12*d - expected_earnings
        if i == 1:
            largest_deficit = 0
        largest_deficit = max(largest_deficit, current_deficit)
        assert missed == largest_deficit and cum_cash == largest_deficit-current_deficit
        if i == 12:
            year_gap = missed
            first_year_float = cum_cash
        all_rows.append(dict(case=case_name, year=y, month=m, opening_usd=cents_display(opening),
                             release_usd=cents_display(release), hours=h, labor_usd=cents_display(receipt),
                             paid_usd=cents_display(p), unpaid_usd=cents_display(lost),
                             closing_usd=cents_display(cum_cash)))

    annual_gap = max(0, 12*(BILL-d) - income_year)
    need = ceildiv(first_year_need, 12)
    assert 12*need >= first_year_need > 12*(need-1)
    assert year_gap == max(0, first_year_need-12*d)
    assert missed == year_gap + (YEARS-1)*annual_gap
    if tag == "catchup":
        # Until the second missed receipt, no deficit is possible.
        # At that point the annual fund runs $200 short per remaining month.
        assert year_gap == (12-off[-1])*20_000
        assert missed_count == int(off[-1] != 12)
    if tag == "capped":
        assert year_gap == annual_gap == 700_000 and not cum_cash
    row = dict(case=case_name, first_empty=off[0] if off else None, second_empty=off[1] if off else None,
               active_hours_per_month=hours, hours_per_year=hours*work_months,
               labor_per_year_usd=cents_display(income_year), annual_prefund_usd=cents_display(12*d),
               minimum_prefund_usd=cents_display(first_year_need), required_monthly_equivalent_usd=cents_display(need),
               annual_income_deficit_usd=cents_display(annual_gap), first_missed_month=first_miss,
               year_one_unpaid_usd=cents_display(year_gap), year_one_unspent_usd=cents_display(first_year_float),
               full_bills=YEARS*12-missed_count, paid_ten_years_usd=cents_display(paid),
               unpaid_ten_years_usd=cents_display(missed), unspent_ten_years_usd=cents_display(cum_cash))
    return row, all_rows


def local_example(d):
    launch_fx = F(4)
    new_fx = launch_fx * F(9, 10)
    local_cpi, us_cpi = F(105, 100), F(102, 100)
    target = BILL * launch_fx * local_cpi
    labor0 = (BILL - d) * launch_fx
    portfolio_ils = d * us_cpi * new_fx
    deficit = target - labor0*local_cpi - portfolio_ils
    assert deficit == d*launch_fx*(local_cpi - us_cpi*F(9, 10))
    assert deficit == 26_400 and target-labor0-portfolio_ils == 96_400
    return {
        "hypothetical_only": True, "later_nominal_budget_ils": cents_display(target),
        "later_nominal_monthly_portfolio_usd": cents_display(d * us_cpi),
        "later_monthly_portfolio_ils": cents_display(portfolio_ils),
        "later_monthly_indexed_labor_ils": cents_display(labor0 * local_cpi),
        "gap_indexed_labor_monthly_ils": cents_display(deficit),
        "gap_indexed_labor_annual_ils": cents_display(12*deficit),
        "gap_fixed_labor_monthly_ils": cents_display(target-labor0-portfolio_ils),
    }


def run():
    d = both(SWITCH, RATE)
    assert d == 50_000 == SWITCH * (RATE-1) / RATE / 12
    assert both(SUPPLIED, RATE) == both(SWITCH, F(1)) == 0
    assert both(SUPPLIED - 100, RATE) is None
    rows = []
    for label, amount, h in (("steady", d, F(1)), ("dip", d, F(7, 10)), ("next_cent", d+1, F(1))):
        ok, end, sequence = annual(amount, first_half=h)
        assert ok == (label != "next_cent")
        assert sum(s["midyear_below_supplied"] for s in sequence) == (YEARS if label == "dip" else 0)
        rows.extend(dict(path=label, monthly_equivalent_usd=cents_display(amount), **r) for r in sequence)
    next_cent_loss = SWITCH-end
    assert next_cent_loss == 12 * sum(RATE**k for k in range(1, YEARS+1))
    cases, examples = [], []
    target = ("uninterrupted", "catchup-01-02", "catchup-11-12", "capped-01-02")
    for tag, h in (("uninterrupted", 100), ("catchup", 120), ("capped", 100)):
        pairs = [()] if tag == "uninterrupted" else combinations(range(1, 13), 2)
        for off in pairs:
            result, events = case(tag, off, h, d)
            cases.append(result)
            if result["case"] in target:
                examples.extend(events)
    assert len(cases) == 133 and len(examples) == 480
    catch = [c for c in cases if c["case"].startswith("catchup")]
    capped = [c for c in cases if c["case"].startswith("capped")]
    histogram = Counter(c["year_one_unpaid_usd"] for c in catch)
    assert histogram == Counter({cents_display(20_000*(12-j)): j-1 for j in range(2, 13)})
    assert sum(c["full_bills"] == 120 for c in catch) == 11
    assert sum(c["full_bills"] == 120 for c in capped) == 0
    assert (min(c["full_bills"] for c in capped), max(c["full_bills"] for c in capped)) == (10, 100)
    total_gain = 12*YEARS*d
    wage_cash = (BILL-d)*12*YEARS
    assert SUPPLIED + (SWITCH-SUPPLIED) + total_gain + wage_cash == SWITCH + BILL*12*YEARS
    report = {
        "scope": "Invented economic counterexamples only. No real trades, wages, prices or access.",
        "annual_check": {
            "supplied_usd": cents_display(SUPPLIED), "switch_usd": cents_display(SWITCH),
            "annual_ceiling_usd": cents_display(12*d), "monthly_equivalent_usd": cents_display(d),
            "next_cent_terminal_deficit_usd": cents_display(next_cent_loss, 8),
            "switch_equals_principal_ceiling_usd": cents_display(both(SUPPLIED, RATE)),
            "flat_real_return_ceiling_usd": cents_display(both(SWITCH, F(1))),
            "switch_one_below_principal": both(SUPPLIED-100, RATE),
            "midyear_marks_usd": [cents_display(SWITCH-12*d), cents_display((SWITCH-12*d)*F(7,10))],
        },
        "attribution_uninterrupted": {
            "savings_above_start_usd": cents_display(SUPPLIED-4_000_000),
            "implied_gain_to_switch_usd": cents_display(SWITCH-SUPPLIED),
            "portfolio_gain_during_spending_usd": cents_display(total_gain),
            "labor_cash_during_spending_usd": cents_display(wage_cash),
            "total_labor_hours_during_spending": int(wage_cash / LABOR),
            "paid_hours_during_spending": int(wage_cash / 5000),
            "labor_share": str(F(wage_cash, total_gain+wage_cash)),
        },
        "repeated_annual_patterns": {
            "cases": len(cases), "calculated_months": len(cases)*12*YEARS,
            "illustrative_months_in_csv": len(examples), "catchup_year_one_missed_usd_by_count": dict(histogram),
            "catchup_successes": 11, "catchup_total": len(catch),
            "capped_successes": 0, "capped_total": len(capped),
            "examples": [c for c in cases if c["case"] in target],
        },
        "local_budget": local_example(d),
    }
    return {"Annual.csv": table(rows), "Cases.csv": table(cases), "Months.csv": table(examples),
            "Results.json": encode(report)}


def main():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use Python 3.12 with assertions enabled.")
    freeze = encode({name: sha(path.read_bytes()) for name, path in SOURCE.items()})
    if sys.argv[1:] == ["--freeze"]:
        with FREEZE.open("xb") as f:
            f.write(freeze)
        return
    if sys.argv[1:] not in ([], ["--record"]) or freeze != FREEZE.read_bytes():
        raise SystemExit("Unexpected arguments or altered design. Preserve this run.")
    files = run()
    files["Receipt.json"] = encode({name: sha(blob) for name, blob in {"Freeze.json":freeze, **files}.items()})
    for name, data in files.items():
        if sys.argv[1:] == ["--record"]:
            with (HERE / name).open("xb") as f:
                f.write(data)
        elif (HERE / name).read_bytes() != data:
            raise ValueError("Output mismatch: " + name)
    print("PASS. 133 fictional work patterns, 15,960 monthly checks, 30 portfolio rows, USD/ILS illustration.")


if __name__ == "__main__":
    main()
