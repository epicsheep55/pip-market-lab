"""Rebuild PIP-282 without importing lead code or reading lead result tables."""
from collections import defaultdict
from itertools import product
import csv
import json
import sys

from market import (ASSETS, BILL, CONTRIBUTIONS, D, EXPECTED, FIXED, HERE, INITIAL,
                    Portfolio, RATES, Risk, SOURCE, ZERO, allocate, boundary_check,
                    days_by_month, digest)

PLAN = "bfd016291bfc86ad43c04c78cd661eeaefeb86fce028d1b2d73554cf17d24125"
KEY = ("start", "fund", "contribution", "cost", "scenario", "policy")
ALTERNATIVES = ("delay", "interruption", "gap_down", "flat_gap", "omit_full", "omit_partial")
PREFIX = "2017-01"
TAIL = "2021-01"
CHARGED = ("standard", "stress")
WITHDRAW = ("partial", "full")
TINY = D("1e-30")


def write_csv(name, rows):
    with (HERE / name).open("w", encoding="utf-8", newline="") as stream:
        out = csv.DictWriter(stream, fieldnames=tuple(rows[0]), lineterminator="\n")
        out.writeheader()
        for row in rows:
            out.writerow({k: format(v, ".15f").rstrip("0").rstrip(".") if isinstance(v, D) else v
                          for k, v in row.items()})


def calculate(case, prices, omissions):
    start, fund, amount, cost, scenario, policy = case
    key = dict(zip(KEY, case))
    calendar = [m for m in prices if m >= start]
    assert len(calendar) == (114 if start == PREFIX else 66)
    omitted = set()
    if scenario.startswith("omit_"):
        omitted = set(omissions[(fund, amount, scenario.removeprefix("omit_"))])
        assert len(omitted) == 12
    acct = Portfolio(RATES[cost], ZERO if cost == "zero" else FIXED)
    due = defaultdict(lambda: ZERO)
    previous_sale = False
    supplied, index = INITIAL, INITIAL
    below, first_cash = ZERO, ZERO
    daily, monthly = Risk(), Risk()
    balance_risk = None
    ledger, intervals, rolling = [], [], []
    under_count = checking_days = 0
    funded_from_losses = 0

    for n, month in enumerate(calendar, 1):
        days = prices[month]
        before = acct.net
        old_fees, old_turnover = acct.fees, acct.turnover
        old_buys, old_sales, old_full = acct.buys, acct.sales, acct.closures
        old_reserve = acct.dollars + acct.exposure - before
        earning = D(amount) if not (scenario == "interruption" and 61 <= n <= 66) else ZERO
        spending = n > 60
        deposit = ZERO if spending else earning
        outside = earning - deposit
        request = BILL - outside if spending else ZERO
        final = n == len(calendar)
        invest = fund != "CASH" and month not in omitted
        entry = 4 if previous_sale else 1
        released = due.pop(n, ZERO)
        release_day = days[3][0] if released else ""
        paid = min(BILL, outside + released)
        excess = released + outside - paid
        shortfall = request + outside - paid
        first_paid = min(BILL, first_cash + outside)
        first_cash += outside - first_paid + released
        gap_move = other_move = allocation = ZERO
        held_count = held_close = 0
        idle_open = idle_preflow = idle_close = ZERO
        sale_at_end = False
        if n == 61:
            balance_risk = Risk(peak=before, when=calendar[59])

        for k, (stamp, values) in enumerate(days, 1):
            previous_mark = acct.net
            previous_position = acct.exposure
            held_count += int(previous_position > 0)
            idle_open += acct.dollars
            in_gap = n >= 62 and k <= 4
            if fund != "CASH":
                if scenario == "flat_gap" and in_gap:
                    # The first four daily returns are zero. Resume from the fourth raw close.
                    acct.last_quote = values[fund]
                else:
                    acct.mark(values[fund])
                if scenario == "gap_down" and n == 62 and k == 1:
                    acct.exposure *= D("0.9")
            movement = acct.exposure - previous_position
            if in_gap:
                gap_move += movement
            else:
                other_move += movement
            if k == 1 and not invest and acct.exposure:
                acct.sell()
            if k == entry and invest:
                acct.invest()

            at_end = k == len(days)
            if at_end:
                original_net = acct.net
                if (final or (policy == "full" and spending)) and acct.exposure:
                    acct.sell()
                    sale_at_end = True
                if spending and policy != "retain":
                    still_in = bool(acct.exposure)
                    if still_in:
                        assert policy == "partial" and not final and acct.dollars == 0
                    allocation = allocate(request, acct.net, supplied, still_in, acct.ticket)
                    assert ZERO <= allocation <= request and allocation * 100 % 1 == 0
                    if still_in and allocation:
                        acct.sell(allocation)
                        sale_at_end = True
                    assert allocation <= acct.dollars
                    if allocation:
                        assert acct.net - allocation >= supplied - D("1e-9")
                        due[n + (2 if scenario == "delay" else 1)] += allocation
                    if scenario == "base" and still_in and cost != "zero":
                        # The full-sale counterfactual starts at this same pre-trade close.
                        buy_gross = (original_net - allocation - acct.ticket) / (1 + acct.rate)
                        ratio = prices[calendar[n]][3][1][fund] / values[fund]
                        advantage = acct.exposure * ratio - buy_gross
                        intervals.append(dict(**key, n=n, month=month, allocation=allocation,
                                              break_even_ratio=buy_gross / acct.exposure,
                                              actual_ratio=ratio, partial_advantage=advantage))
                end_mark = acct.net
                purchase_gain = end_mark - before
                assert not final or acct.exposure == 0

            index *= acct.net / previous_mark
            daily.record(index, stamp)
            below = max(below, supplied - acct.net)
            idle_preflow += acct.dollars
            if at_end:
                acct.dollars += deposit - allocation
                supplied += deposit
                monthly.record(index, stamp)
            held_close += int(acct.exposure > 0)
            idle_close += acct.dollars
            assert acct.dollars >= 0 and acct.exposure >= 0 and acct.net > 0
            if spending:
                checking_days += 1
                under_count += int(acct.net < supplied - D("1e-9"))
                balance_risk.record(acct.net, stamp)

        previous_sale = sale_at_end
        reserve = acct.dollars + acct.exposure - acct.net
        gross = gap_move + other_move
        fees = acct.fees - old_fees
        gain = gross - fees - (reserve - old_reserve)
        assert abs(gain - purchase_gain) < TINY
        assert abs(acct.net - before - deposit + allocation - gain) < TINY
        if abs(gain) < TINY:
            gain = ZERO
        if fund == "CASH":
            assert gain == 0 and acct.net == supplied and acct.turnover == 0
        if allocation and gain < 0:
            funded_from_losses += 1
        trailing = ""
        if n >= 12:
            trailing = sum(m["gain"] for m in ledger[-11:]) + gain
            rolling.append((trailing, month))
        ledger.append(dict(**key, n=n, month=month, opening=before, closing=acct.net,
                           deposit=deposit, earned=earning, supplied=supplied, spending=int(spending),
                           external_spent=outside, gain=gain, rolling_12=trailing, allocated=allocation,
                           released=released, release_day=release_day, pending=sum(due.values(), ZERO),
                           gap_available=shortfall, excess=excess, paid=paid, fees=fees,
                           turnover=acct.turnover - old_turnover, buys=acct.buys - old_buys,
                           sales=acct.sales - old_sales, full_sales=acct.closures - old_full,
                           drawdown=daily.maximum, peak_principal_gap=below, gross_gap=gap_move,
                           gross_other=other_move, gross_gain=gross, exit_reserve=reserve,
                           reserve_change=reserve - old_reserve, holding_days=held_count,
                           held_close=held_close, idle_open=idle_open, idle_preflow=idle_preflow,
                           idle_close=idle_close, first_session_paid=first_paid, late_cash=first_cash,
                           first_session_gap=outside + request - first_paid, unit_index=index,
                           first_session=days[0][0], fourth_session=days[3][0], last_session=days[-1][0]))

    def total(field, start_i=0, stop_i=None):
        return sum((v[field] for v in ledger[start_i:stop_i]), ZERO)

    spending_rows = ledger[60:]
    net = total("gain")
    pending = sum(due.values(), ZERO)
    best, best_end = max(rolling, key=lambda item: item[0])
    worst, worst_end = min(rolling, key=lambda item: item[0])
    worst_row = min(ledger, key=lambda r: r["gain"])
    best_start = calendar.index(best_end) - 11
    if (start, cost, scenario) == (PREFIX, "standard", "base") and policy in WITHDRAW:
        omissions[fund, amount, policy] = tuple(calendar[best_start:best_start + 12])
    assert abs(acct.dollars + total("allocated") - supplied - net) < TINY
    assert abs(acct.dollars + total("paid") + total("excess") + pending -
               INITIAL - total("earned") - net) < TINY
    assert abs(total("first_session_paid") + first_cash - total("external_spent") - total("released")) < TINY
    assert abs(total("gross_gain") - acct.fees - net) < TINY
    assert total("allocated") == total("released") + pending
    assert total("deposit") == amount * 60 and supplied == INITIAL + amount * 60
    assert acct.exposure == 0 and acct.dollars == acct.net
    assert spending_rows[0]["released"] == 0
    assert spending_rows[0]["gap_available"] >= BILL - amount
    if scenario in ("delay", "base"):
        assert total("excess") == 0
    report = dict(**key, months=len(ledger), end=calendar[-1], total_earned=total("earned"),
                  deposits=total("deposit"), supplied=supplied, final_cash=acct.dollars,
                  gain=net, average_gain=net / len(ledger), first_12_gain=total("gain", 0, 12),
                  first_16_gain=total("gain", 0, 16), after_12_gain=total("gain", 12),
                  last_12_gain=total("gain", -12), last_month_gain=ledger[-1]["gain"],
                  hits_48k=sum(v >= BILL * 12 for v, _ in rolling), best_rolling_end=best_end,
                  best_rolling_gain=best, worst_rolling_end=worst_end, worst_rolling_gain=worst,
                  months_4k=sum(m["gain"] >= BILL for m in ledger),
                  losing_months=sum(m["gain"] < 0 for m in ledger),
                  worst_month=worst_row["month"], worst_gain=worst_row["gain"],
                  drawdown=daily.maximum, max_below_principal=below, fees=acct.fees, turnover=acct.turnover,
                  buys=acct.buys, sales=acct.sales, full_sales=acct.closures,
                  spending_months=len(spending_rows), start_spending_cash=ledger[59]["closing"],
                  spending_phase_gain=total("gain", 60), external_spent=total("external_spent"),
                  allocated=total("allocated"), released=total("released"), pending=pending,
                  full_allocations=sum(m["allocated"] + m["external_spent"] == BILL for m in spending_rows),
                  partial_allocations=sum(0 < m["allocated"] < BILL - m["external_spent"] for m in spending_rows),
                  zero_allocations=sum(m["allocated"] == 0 for m in spending_rows),
                  first_short=spending_rows[0]["month"],
                  full_available=sum(m["paid"] == BILL for m in spending_rows),
                  full_from_current=sum(m["gain"] >= BILL - m["external_spent"] for m in spending_rows),
                  target=BILL * len(spending_rows), paid=total("paid"),
                  available_shortfall=total("gap_available"), available_excess=total("excess"),
                  opening_wealth_used=max(ZERO, total("allocated") - total("gain", 60)),
                  ending_below_supplied=max(ZERO, supplied - acct.dollars),
                  gross_gap=total("gross_gap"), gross_other=total("gross_other"), gross_gain=total("gross_gain"),
                  holding_days=total("holding_days"), held_close=total("held_close"),
                  idle_open=total("idle_open"), idle_preflow=total("idle_preflow"), idle_close=total("idle_close"),
                  first_session_full=sum(m["first_session_paid"] == BILL for m in spending_rows),
                  first_session_shortfall=total("first_session_gap"), late_cash=first_cash,
                  peak=daily.top, trough=daily.bottom, monthly_drawdown=monthly.maximum,
                  month_peak=monthly.top, month_trough=monthly.bottom, spending_days=checking_days,
                  spending_days_below_supplied=under_count, spending_account_drawdown=balance_risk.maximum,
                  spending_account_peak=balance_risk.top, spending_account_trough=balance_risk.bottom,
                  allocated_in_losing_months=funded_from_losses,
                  omission_start=min(omitted, default=""), omission_end=max(omitted, default=""))
    return report, ledger, intervals


def cases():
    yield from product((PREFIX, TAIL), ASSETS, CONTRIBUTIONS, CHARGED, ("base",), (*WITHDRAW, "retain"))
    yield from product((PREFIX,), ASSETS[:-1], CONTRIBUTIONS, CHARGED, ALTERNATIVES, WITHDRAW)
    yield from product((PREFIX,), ASSETS[:-1], CONTRIBUTIONS, ("zero",), ("base", "flat_gap"), WITHDRAW)


def rebuild():
    assert digest(HERE.parent / "Plan.md") == PLAN
    prices = days_by_month()
    reports, months, breaks, omit = {}, {}, [], {}
    for case in cases():
        assert case not in reports
        reports[case], months[case], pairs = calculate(case, prices, omit)
        breaks.extend(pairs)
    assert (len(reports), sum(map(len, months.values())), len(breaks)) == (396, 41688, 1044)
    for fund, money, cost, policy in product(ASSETS[:-1], CONTRIBUTIONS, CHARGED, WITHDRAW):
        idx = (PREFIX, fund, money, cost)
        base = months[idx + ("base", policy)]
        delay = months[idx + ("delay", policy)]
        flat = months[idx + ("flat_gap", policy)]
        for b, d, f in zip(base, delay, flat, strict=True):
            assert b["first_session_paid"] == d["paid"]
            assert b["late_cash"] + b["pending"] == d["pending"]
            assert b["closing"] == d["closing"]
            if policy == "full":
                assert b["closing"] == f["closing"]
    for fund, money in product(ASSETS[:-1], CONTRIBUTIONS):
        idx = (PREFIX, fund, money, "zero", "flat_gap")
        for p, f in zip(months[idx + ("partial",)], months[idx + ("full",)], strict=True):
            assert abs(p["closing"] - f["closing"]) < TINY and p["allocated"] == f["allocated"]
    assert abs(reports[PREFIX, "QQQ", 2000, "standard", "base", "full"]["gain"] - D("474890.11")) < D(".005")
    assert abs(reports[PREFIX, "QQQ", 2000, "standard", "omit_full", "full"]["gain"] - D("337024.25")) < D(".005")
    return reports, months, breaks


def seal():
    receipt = {
        "python": sys.version.split()[0],
        "archive": EXPECTED,
        "plan": PLAN,
        "method": digest(HERE / "Method.md"),
        "market": digest(HERE / "market.py"),
        "rebuild": digest(HERE / "rebuild.py"),
    }
    assert digest(SOURCE) == EXPECTED and digest(HERE.parent / "Plan.md") == PLAN
    path = HERE / "Inputs.json"
    if path.exists():
        assert json.loads(path.read_text(encoding="ascii")) == receipt, "Preserve earlier release before revising"
    else:
        path.write_text(json.dumps(receipt, indent=2) + "\n", encoding="ascii")


def main():
    seal()
    if "--seal" in sys.argv:
        return
    reports, months, breaks = rebuild()
    primary = [m for c, ledger in months.items() if c[:5] == (PREFIX, "QQQ", 2000, "standard", "base")
               for m in ledger]
    write_csv("Rebuilt.csv", list(reports.values()))
    write_csv("Primary.csv", primary)
    write_csv("Thresholds.csv", breaks)
    write_csv("Boundary.csv", boundary_check())
    summary = {
        "accounts": len(reports), "months": sum(map(len, months.values())),
        "independent_intervals": len(breaks), "archived_primary_months": len(primary),
        "distinct_sessions": 2385, "distinct_months": 114, "unpriced": 0,
        "matched_delay_months": 36 * 114, "matched_zero_cost_flat_months": 9 * 114,
        "full_sale_flat_months": 18 * 114, "synthetic_boundary_rows": len(boundary_check()),
        "daily_marks": sum(2385 if c[0] == PREFIX else 1378 for c in reports),
        "hashes": {p: digest(HERE / p) for p in
                   ("Inputs.json", "Rebuilt.csv", "Primary.csv", "Thresholds.csv", "Boundary.csv")},
    }
    (HERE / "Rebuilt.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="ascii")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
