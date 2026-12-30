"""Frozen, purely local PIP-282 sizing challenge. Python 3.12, standard library."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from fractions import Fraction as F
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRICES = HERE.parents[2] / "multi_asset" / "Adjusted.csv"
ARCHIVE_HASH = "09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58"
PLAN_HASH = "052ef31a75c460e78eee792f47d87e6b11e03dd3a232636add578507d5a9c434"
ZERO, ONE = F(0), F(1)
FEE = F(1, 2000)
BUY, SELL = ONE + FEE, ONE - FEE
BASE, BILL = F(40_000), F(4_000)
FUNDS = ("QQQ", "SPY")
EARNINGS = (0, 1000, 2000)
METHODS = ("exact", "prior", "prior_plus_1pct")
FIRST, LAST = "2017-01-03", "2026-06-30"
MONTHS = tuple(f"{2017+i//12:04d}-{i%12+1:02d}" for i in range(114))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def checked_sources():
    assert sys.version_info[:2] == (3, 12) and __debug__ and sys.dont_write_bytecode
    assert digest(PRICES) == ARCHIVE_HASH and digest(HERE / "Plan.md") == PLAN_HASH
    return {
        "multi_asset/Adjusted.csv": ARCHIVE_HASH,
        "Plan.md": PLAN_HASH,
        "replay.py": digest(HERE / "replay.py"),
    }


def freeze():
    sources = checked_sources()
    path = HERE / "Seal.json"
    if not path.exists():
        with path.open("x", encoding="utf-8", newline="\n") as out:
            json.dump({"utc": datetime.now(timezone.utc).isoformat(), "inputs": sources},
                      out, sort_keys=True, indent=2)
            out.write("\n")
    assert json.loads(path.read_text(encoding="utf-8"))["inputs"] == sources


def get_history():
    calendar = defaultdict(list)
    series = {fund: {} for fund in FUNDS}
    days = []
    with PRICES.open(encoding="ascii", newline="") as fh:
        for r in csv.DictReader(fh):
            day = r["Date"]
            if not "2017-01-01" <= day <= LAST:
                continue
            assert date.fromisoformat(day).weekday() < 5
            assert not days or day > days[-1]
            days.append(day)
            calendar[day[:7]].append(day)
            for fund in FUNDS:
                value = F(r[fund])
                assert value > 0
                series[fund][day] = value
    assert (len(days), days[0], days[-1]) == (2385, FIRST, LAST)
    assert tuple(calendar) == MONTHS and all(len(v) >= 4 for v in calendar.values())
    return calendar, series


def fmt(x, digits=2):
    with localcontext() as ctx:
        ctx.prec = 60
        return format(Decimal(x.numerator) / Decimal(x.denominator), f".{digits}f")


def cents(x):
    return F(max(0, (100*x)//1), 100)


def net(units, price):
    return units * price * SELL - ONE if units else ZERO


def plan(units, idle, price, principal, gap):
    """Optimal benchmark allocation given one price. Cash and units are pre-trade."""
    surplus = idle + net(units, price) - principal
    cash_only = cents(min(gap, idle, surplus))
    with_sale = cents(min(gap, surplus - ONE))
    if with_sale <= cash_only:
        return cash_only, ZERO
    order = (with_sale - idle + ONE) / (price * SELL)
    assert 0 < order < units
    return with_sale, order


def realize(units, idle, price, principal, gap, order):
    assert 0 <= order <= units
    remaining = units - order
    available = idle + net(order, price)
    residual = net(remaining, price)
    assert available >= 0 and residual >= 0
    earmark = cents(min(gap, available, available + residual - principal))
    free = available - earmark
    assert free >= 0 and (earmark == 0 or free + residual >= principal)
    return remaining, free, earmark


@dataclass(frozen=True)
class Due:
    amount: F = ZERO
    capital_gap: F = ZERO
    size_gap: F = ZERO


def simulate(calendar, quotes, fund, income, method):
    gap = BILL - income
    supplied, idle, units = BASE, BASE, ZERO
    wealth, gains, pending, paid, allocated = BASE, ZERO, Due(), ZERO, ZERO
    rows, misses, cap_losses, order_losses, gains_by_month = [], [], [], [], []
    sale_costs, buy_costs, max_idle = ZERO, ZERO, ZERO
    buys = sales = 0
    for index, month in enumerate(MONTHS):
        first, *_, previous, close = calendar[month]
        fourth = calendar[month][3]
        spending, terminal = index >= 60, index == 113
        opening = wealth
        opening_units, opening_idle = units, idle
        opening_pending = pending
        earnings_for_bills = income if spending else 0
        deposit = 0 if spending else income
        budget = idle if index <= 60 else ZERO
        purchase = (budget - ONE) / BUY if budget else ZERO
        buy_fee = budget - purchase
        if budget:
            assert budget > ONE
            units += purchase / quotes[first]
            idle -= budget
            buys += 1
            buy_costs += buy_fee
        release = opening_pending.amount
        paid += release
        startup = gap if index == 60 else ZERO
        uncovered = gap - release if spending else ZERO
        assert uncovered == startup + opening_pending.capital_gap + opening_pending.size_gap
        if spending:
            misses.append(uncovered)
            cap_losses.append(opening_pending.capital_gap)
            order_losses.append(opening_pending.size_gap)
        sizing_date = ""
        order = q_target = best = amount = ticket = ZERO
        before_sale_idle, before_sale_units = idle, units
        if spending:
            if terminal:
                # Full liquidation was unconditional. The last cash stays pending.
                order = units
                best = cents(min(gap, idle + net(order, quotes[close]) - supplied))
                q_target = best
            else:
                sizing_date = close if method == "exact" else previous
                q_target, order = plan(units, idle, quotes[sizing_date], supplied, gap)
                if method == "prior_plus_1pct":
                    order = min(units, order * F(101, 100))
                # Diagnostic only. The committed order cannot change from this point.
                best, _ = plan(units, idle, quotes[close], supplied, gap)
            units, idle, amount = realize(units, idle, quotes[close], supplied, gap, order)
            assert amount <= best and ((method != "exact" and not terminal) or amount == best)
            if order:
                ticket = ONE + order * quotes[close] * FEE
                sales += 1
                sale_costs += ticket
            if not terminal:
                max_idle = max(max_idle, idle)
            pending = Due(amount, gap - best, best - amount)
            allocated += amount
        supplied += deposit
        idle += deposit
        wealth = idle + net(units, quotes[close])
        gain = wealth + amount - deposit - opening
        gains += gain
        gains_by_month.append(gain)
        assert supplied + gains == wealth + allocated
        assert allocated == paid + pending.amount
        if index == 59:
            switch_estimate = wealth
        rows.append({
            "fund": fund, "monthly_income": income, "method": method, "month": month,
            "first_session": first, "buy_date": first if budget else "",
            "release_check_date": fourth if index > 60 else "", "size_date": sizing_date,
            "last_session": close, "terminal": int(terminal),
            "open_value": fmt(opening, 8), "open_idle": fmt(opening_idle, 8),
            "open_units": fmt(opening_units, 12),
            "buy_budget": fmt(budget), "buy_fee": fmt(buy_fee, 8),
            "deposit": deposit, "outside_spent": earnings_for_bills, "supplied": fmt(supplied),
            "released": fmt(release), "household_funded": fmt(release + earnings_for_bills),
            "gap": fmt(uncovered), "startup_gap": fmt(startup),
            "capital_gap": fmt(opening_pending.capital_gap),
            "sizing_gap": fmt(opening_pending.size_gap),
            "before_sale_units": fmt(before_sale_units, 12),
            "before_sale_idle": fmt(before_sale_idle, 8),
            "target_when_sized": fmt(q_target) if not terminal else "",
            "sold_units": fmt(order, 12), "sale_fee": fmt(ticket, 8),
            "sale_proceeds": fmt(net(order, quotes[close]), 8),
            "max_if_sized_at_close": fmt(best), "allocated": fmt(amount),
            "end_units": fmt(units, 12), "end_idle": fmt(idle, 8),
            "estimated_exit_fee": fmt(ONE + units * quotes[close] * FEE if units else ZERO, 8),
            "end_value": fmt(wealth, 8), "gain": fmt(gain, 8),
        })
    assert units == 0 and len(misses) == 54 and supplied == BASE + 60*income
    assert sum(misses) == gap + sum(cap_losses) + sum(order_losses)
    assert BASE + 114*income + gains == wealth + pending.amount + paid + 54*income
    assert misses[0] == gap and paid + sum(misses) == 54 * gap
    assert sum(gains_by_month[60:]) == wealth + allocated - switch_estimate
    later = misses[1:]
    worst = max(later)
    account = {
        "fund": fund, "monthly_income": income, "method": method,
        "principal": fmt(supplied), "gap_per_month": fmt(gap), "buy_count": buys,
        "sale_count": sales, "buy_fees": fmt(buy_costs), "sale_fees": fmt(sale_costs),
        "total_fees": fmt(buy_costs + sale_costs), "at_switch": fmt(switch_estimate),
        "spending_gain": fmt(sum(gains_by_month[60:])), "lifetime_gain": fmt(gains),
        "investment_gain_per_month": fmt(gains/114), "free_final_cash": fmt(wealth),
        "outside_spent": 54*income, "allocated": fmt(allocated),
        "released": fmt(paid), "pending": fmt(pending.amount),
        "household_funded": fmt(paid + 54*income), "all_gap": fmt(sum(misses)),
        "startup_gap": fmt(gap), "after_start_gap": fmt(sum(later)),
        "capital_gap": fmt(sum(cap_losses)), "sizing_gap": fmt(sum(order_losses)),
        "full_of_54": misses.count(0), "partial": sum(0 < m < gap for m in misses),
        "zero_releases": misses.count(gap), "full_2022": misses[:12].count(0),
        "gap_2022": fmt(sum(misses[:12])), "full_2023_to_end": misses[12:].count(0),
        "gap_2023_to_end": fmt(sum(misses[12:])),
        "one_cent_misses": later.count(F(1,100)),
        "misses_up_to_1": sum(0 < m <= 1 for m in later),
        "misses_up_to_10": sum(0 < m <= 10 for m in later),
        "misses_up_to_50": sum(0 < m <= 50 for m in later),
        "misses_above_50": sum(m > 50 for m in later),
        "max_later_miss": fmt(worst),
        "worst_later_month": MONTHS[61+later.index(worst)] if worst else "",
        "max_sizing_gap": fmt(max(order_losses)),
        "worst_sizing_month": MONTHS[60+order_losses.index(max(order_losses))] if max(order_losses) else "",
        "months_with_sizing_gap": sum(m > 0 for m in order_losses),
        "peak_unused_proceeds": fmt(max_idle),
    }
    return rows, account, misses, gains, wealth, pending.amount


def result_bytes(records):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=records[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return out.getvalue().encode("ascii")


def json_bytes(data):
    return (json.dumps(data, sort_keys=True, indent=2) + "\n").encode("ascii")


def emit(name, data):
    path = HERE / name
    if path.exists():
        assert path.read_bytes() == data, f"Refusing to overwrite changed evidence {name}"
    else:
        with path.open("xb") as fp:
            fp.write(data)
    return digest(path)


def score():
    assert json.loads((HERE / "Seal.json").read_text())["inputs"] == checked_sources()
    calendar, quotes = get_history()
    records, accounts, pairs = [], [], []
    for fund in FUNDS:
        for income in EARNINGS:
            for method in METHODS:
                rows, account, misses, gains, wealth, pending = simulate(
                    calendar, quotes[fund], fund, income, method
                )
                records.extend(rows)
                accounts.append(account)
                if method == "exact":
                    reference, benchmark_gains = misses, gains
                    benchmark_cash, benchmark_pending = wealth, pending
                    continue
                comparisons = list(zip(reference, misses, strict=True))
                lost = sum(a == 0 and b > 0 for a, b in comparisons)
                gained = sum(a > 0 and b == 0 for a, b in comparisons)
                delta = sum(misses) - sum(reference)
                assert gains - benchmark_gains == wealth - benchmark_cash - delta + pending - benchmark_pending
                pairs.append({
                    "fund": fund, "monthly_income": income, "method": method,
                    "exact_full": reference.count(0), "full": misses.count(0),
                    "became_unfunded": lost, "became_funded": gained,
                    "same_months": sum(a == b for a, b in comparisons),
                    "worse_months": sum(a < b for a, b in comparisons),
                    "better_months": sum(a > b for a, b in comparisons),
                    "extra_gap": fmt(delta), "extra_investment_gain": fmt(gains - benchmark_gains),
                    "extra_free_cash": fmt(wealth - benchmark_cash),
                    "extra_pending": fmt(pending - benchmark_pending),
                    "both_metrics_at_least_as_good": int(gained >= lost and delta <= 0)
                })
    assert (len(records), len(accounts), len(pairs)) == (2052, 18, 12)
    receipts = {name: emit(name, result_bytes(table)) for name, table in (
        ("Monthly.csv", records), ("Accounts.csv", accounts), ("Pairs.csv", pairs))}
    summary = {
        "first_date": FIRST, "last_date": LAST, "unique_sessions": sum(map(len, calendar.values())),
        "calendar_months": len(calendar), "distinct_fund_day_observations": 2*sum(map(len, calendar.values())),
        "missing_prices": 0, "imputations": 0, "real_orders": 0, "unpriced_exits": 0,
        "accounts": len(accounts), "account_months": len(records), "pairs": len(pairs),
        "peers_with_at_least_one_lost_month": sum(r["became_unfunded"] > 0 for r in pairs),
        "peers_with_larger_aggregate_gap": sum(F(r["extra_gap"]) > 0 for r in pairs),
        "peers_matching_or_improving_both": sum(r["both_metrics_at_least_as_good"] for r in pairs),
        "hashes": {"Seal.json": digest(HERE / "Seal.json"), **receipts},
    }
    emit("Summary.json", json_bytes(summary))
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    command = argparse.ArgumentParser()
    command.add_argument("action", choices=("freeze", "score"))
    args = command.parse_args()
    if args.action == "freeze":
        freeze()
    else:
        score()
