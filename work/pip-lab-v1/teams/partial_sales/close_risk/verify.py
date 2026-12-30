"""Independent arithmetic check by the timing specialist, using daily dollar returns.

No reference-engine imports. Dates, cash schedules, order sizes, reported fields
and pair totals are rebuilt from the single permitted local file.
"""
from __future__ import annotations

import csv
import hashlib
import itertools
import json
import sys
from collections import Counter
from decimal import Decimal as D, ROUND_FLOOR, getcontext
from pathlib import Path

assert __debug__ and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
getcontext().prec = 90
HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[2] / "multi_asset" / "Adjusted.csv"
SOURCE = "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
TINY = D("1e-55")
RATE = D(".00050")
ZERO = D(0)
FEE = D(1)
COUNT = Counter()


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def read(name):
    with (HERE / name).open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


def rounded_down(amount):
    return max(ZERO, (amount + TINY).quantize(D(".01"), rounding=ROUND_FLOOR))


def expected_fees(gross):
    return gross * RATE + FEE if gross > TINY else ZERO


def estimate(gross, idle, supplied, request):
    """Consider a no-sale allocation first, then the additional fixed charge."""
    spendable = max(ZERO, gross + idle - supplied - expected_fees(gross))
    using_cash = rounded_down(min(request, spendable, idle))
    with_ticket = rounded_down(min(request, spendable - FEE))
    if using_cash >= with_ticket:
        return using_cash, ZERO
    dollars_to_sell = (with_ticket + FEE - idle) / (1 - RATE)
    assert ZERO < dollars_to_sell < gross
    return with_ticket, dollars_to_sell


def verify_row(name, actual, expected):
    assert set(actual) == set(expected), (name, set(actual) ^ set(expected))
    for field, ref in expected.items():
        value = actual[field]
        if isinstance(ref, D):
            decimals = len(value.split(".")[-1]) if "." in value else 0
            tolerance = D(5).scaleb(-decimals-1) + TINY
            ok = abs(D(value) - ref) <= tolerance
        else:
            ok = value == str(ref)
        assert ok, (name, actual["fund"], actual["monthly_income"], actual["method"],
                    actual.get("month"), field, value, ref)
        COUNT[name] += 1


def build(fund, income, mode, history):
    gross = idle = ZERO
    # Use principal as cumulative deposits only, including the initial capital.
    balance = idle = principal = D(40_000)
    request = D(4_000-income)
    buy_fees = sell_fees = received = earmarked = peak_cash = ZERO
    payout = delayed_cap = delayed_size = ZERO
    purchases = sells = 0
    trace, deficits, availability, sizes, economic = [], [], [], [], []
    prior_close = None
    key = {"fund": fund, "monthly_income": income, "method": mode}
    for n, (month, daily) in enumerate(history, 1):
        begin = balance
        opening_idle = idle
        begin_units = gross / prior_close if prior_close else ZERO
        purchase = buy_fee = sale_qty = forecast = ZERO
        earnings = income if n >= 61 else 0
        internal_add = income - earnings
        receipt = payout
        lag_cap, lag_size = delayed_cap, delayed_size
        miss = request - receipt if n >= 61 else ZERO
        delay = request if n == 61 else ZERO
        sizing_day = ""
        for day_no, (day, prices) in enumerate(daily, 1):
            close = prices[fund]
            if prior_close is not None:
                gross *= close / prior_close
            prior_close = close
            if day_no == 1 and n <= 61 and idle > TINY:
                purchase = idle
                buy_fee = (purchase * RATE + FEE) / (1 + RATE)
                gross += purchase - buy_fee
                idle = ZERO
                purchases += 1
                buy_fees += buy_fee
            if day_no == 4 and n > 61:
                received += receipt
            if 61 <= n <= 113 and day_no == len(daily) - int(mode != "exact"):
                sizing_day = day
                forecast, dollars = estimate(gross, idle, principal, request)
                multiplier = D("1.01") if mode == "prior_plus_1pct" else D(1)
                sale_qty = min(gross, dollars * multiplier) / close
        gross_before, free_before = gross, idle
        out_fee = net_proceeds = best = amount = ZERO
        if n >= 61:
            deficits.append(miss)
            availability.append(lag_cap)
            sizes.append(lag_size)
            if n == 114:
                sale_qty = gross / close
                best = rounded_down(min(request, gross + idle - principal - expected_fees(gross)))
            else:
                best, _unused = estimate(gross, idle, principal, request)
            traded = sale_qty * close
            if traded > TINY:
                out_fee = expected_fees(traded)
                net_proceeds = traded - out_fee
                idle += net_proceeds
                gross -= traded
                if abs(gross) < TINY:
                    gross = ZERO
                sell_fees += out_fee
                sells += 1
            amount = rounded_down(min(idle, request, gross + idle - expected_fees(gross) - principal))
            idle -= amount
            if abs(idle) < TINY:
                idle = ZERO
            assert gross >= 0 and idle >= 0 and amount <= best
            if amount > 0:
                assert idle + gross - expected_fees(gross) >= principal - TINY
            payout = amount
            delayed_cap, delayed_size = request - best, best - amount
            earmarked += payout
            if n != 114:
                peak_cash = max(peak_cash, idle)
        idle += internal_add
        principal += internal_add
        balance = idle + gross - expected_fees(gross)
        economic.append(balance - begin - internal_add + amount)
        if n == 60:
            transition = balance
        assert abs(earmarked - received - payout) < TINY
        assert abs(balance + earmarked - principal - sum(economic)) < TINY
        assert abs(miss - delay - lag_size - lag_cap) < TINY
        trace.append({
            **key, "month": month, "first_session": daily[0][0],
            "buy_date": daily[0][0] if purchase else "",
            "release_check_date": daily[3][0] if n > 61 else "",
            "size_date": sizing_day, "last_session": daily[-1][0], "terminal": int(n == 114),
            "open_value": begin, "open_idle": opening_idle, "open_units": begin_units,
            "buy_budget": purchase, "buy_fee": buy_fee, "deposit": internal_add,
            "outside_spent": earnings, "supplied": principal, "released": receipt,
            "household_funded": earnings + receipt, "gap": miss, "startup_gap": delay,
            "capital_gap": lag_cap, "sizing_gap": lag_size, "before_sale_units": gross_before/close,
            "before_sale_idle": free_before, "target_when_sized": forecast if n != 114 else "",
            "sold_units": sale_qty, "sale_fee": out_fee, "sale_proceeds": net_proceeds,
            "max_if_sized_at_close": best, "allocated": amount, "end_units": gross/close,
            "end_idle": idle, "estimated_exit_fee": expected_fees(gross),
            "end_value": balance, "gain": economic[-1],
        })
    assert gross == 0 and principal == 40_000 + 60*income
    assert abs(40_000 + 114*income + sum(economic) - balance - 54*income - received - payout) < TINY
    after = deficits[1:]
    peak, peak_size = max(after), max(sizes)
    account = {
        **key, "principal": principal, "gap_per_month": request, "buy_count": purchases,
        "sale_count": sells, "buy_fees": buy_fees, "sale_fees": sell_fees,
        "total_fees": buy_fees + sell_fees, "at_switch": transition,
        "spending_gain": sum(economic[60:]), "lifetime_gain": sum(economic),
        "investment_gain_per_month": sum(economic)/114, "free_final_cash": balance,
        "outside_spent": 54*income, "allocated": earmarked, "released": received,
        "pending": payout, "household_funded": received + 54*income,
        "all_gap": sum(deficits), "startup_gap": request, "after_start_gap": sum(after),
        "capital_gap": sum(availability), "sizing_gap": sum(sizes),
        "full_of_54": deficits.count(0), "partial": sum(0 < a < request for a in deficits),
        "zero_releases": deficits.count(request), "full_2022": deficits[:12].count(0),
        "gap_2022": sum(deficits[:12]), "full_2023_to_end": deficits[12:].count(0),
        "gap_2023_to_end": sum(deficits[12:]), "one_cent_misses": after.count(D(".01")),
        "misses_up_to_1": sum(0 < a <= 1 for a in after),
        "misses_up_to_10": sum(0 < a <= 10 for a in after),
        "misses_up_to_50": sum(0 < a <= 50 for a in after),
        "misses_above_50": sum(a > 50 for a in after),
        "max_later_miss": peak, "worst_later_month": history[61+after.index(peak)][0] if peak else "",
        "max_sizing_gap": peak_size,
        "worst_sizing_month": history[60+sizes.index(peak_size)][0] if peak_size else "",
        "months_with_sizing_gap": sum(a > 0 for a in sizes), "peak_unused_proceeds": peak_cash,
    }
    return trace, account, deficits


def summarize_pairs(base, alt, ref, gaps):
    diffs = [b-a for a,b in zip(ref, gaps, strict=True)]
    regain = sum(b == 0 < a for a,b in zip(ref, gaps, strict=True))
    dropped = sum(a == 0 < b for a,b in zip(ref, gaps, strict=True))
    return {
        "fund": alt["fund"], "monthly_income": alt["monthly_income"], "method": alt["method"],
        "exact_full": ref.count(0), "full": gaps.count(0), "became_unfunded": dropped,
        "became_funded": regain, "same_months": diffs.count(0),
        "worse_months": sum(d > 0 for d in diffs), "better_months": sum(d < 0 for d in diffs),
        "extra_gap": sum(diffs), "extra_investment_gain": alt["lifetime_gain"] - base["lifetime_gain"],
        "extra_free_cash": alt["free_final_cash"] - base["free_final_cash"],
        "extra_pending": alt["pending"] - base["pending"],
        "both_metrics_at_least_as_good": int(sum(diffs) <= 0 and gaps.count(0) >= ref.count(0))
    }


def main():
    assert sha(ARCHIVE) == SOURCE
    sealed = json.loads((HERE / "Seal.json").read_text())
    for path, digest in sealed["inputs"].items():
        assert sha(ARCHIVE if "/" in path else HERE / path) == digest
    summary = json.loads((HERE / "Summary.json").read_text())
    for path, digest in summary["hashes"].items():
        assert sha(HERE / path) == digest
    by_day = {}
    with ARCHIVE.open(encoding="ascii") as fh:
        for row in csv.DictReader(fh):
            date = row["Date"]
            if "2017-01" <= date[:7] <= "2026-06":
                assert date not in by_day
                by_day[date] = {f: D(row[f]) for f in ("QQQ", "SPY")}
                assert all(x.is_finite() and x > 0 for x in by_day[date].values())
    history = [(m, list(days)) for m, days in itertools.groupby(
        sorted(by_day.items()), key=lambda pair: pair[0][:7])]
    assert len(by_day) == summary["unique_sessions"] == 2385
    assert len(history) == 114 and all(len(dates) >= 4 for _, dates in history)
    reference_rows, reference_accounts, reference_pairs = [], [], []
    for fund, income in itertools.product(("QQQ", "SPY"), (0, 1000, 2000)):
        for mode in ("exact", "prior", "prior_plus_1pct"):
            rows, account, gaps = build(fund, income, mode, history)
            reference_rows.extend(rows)
            reference_accounts.append(account)
            if mode == "exact":
                base, baseline = account, gaps
            else:
                reference_pairs.append(summarize_pairs(base, account, baseline, gaps))
    for filename, expected in [("Monthly.csv", reference_rows), ("Accounts.csv", reference_accounts),
                               ("Pairs.csv", reference_pairs)]:
        for actual, target in zip(read(filename), expected, strict=True):
            verify_row(filename, actual, target)
    assert summary["accounts"] == len(reference_accounts) == 18
    assert summary["pairs"] == len(reference_pairs) == 12
    assert summary["account_months"] == len(reference_rows) == 2052
    assert summary["peers_with_at_least_one_lost_month"] == sum(p["became_unfunded"] > 0 for p in reference_pairs)
    assert summary["peers_with_larger_aggregate_gap"] == sum(p["extra_gap"] > 0 for p in reference_pairs)
    assert summary["peers_matching_or_improving_both"] == sum(p["both_metrics_at_least_as_good"] for p in reference_pairs)
    print(json.dumps({"fields": dict(COUNT), "total": sum(COUNT.values()),
                      "dates": len(by_day), "funds": 2, "replayed_accounts": len(reference_accounts),
                      "method": "90-digit decimal daily dollar returns, independent of replay.py"}))


if __name__ == "__main__":
    main()
