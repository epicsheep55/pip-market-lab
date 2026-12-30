"""Supplement the frozen replay with per-day extrema, sale dates and secondary tables."""
from collections import defaultdict
from statistics import median
from market import BILL, D, INITIAL, RATES, ZERO, days_by_month
from rebuild import KEY, TINY


def extra(case, account, monthly, calendar):
    _, fund, _, cost, scenario, _ = case
    fee = D(cost != "zero")
    rate = RATES[cost]
    cash, holdings = INITIAL, ZERO
    previous = None
    for i, row in enumerate(monthly):
        days = calendar[row["month"]]
        is_fund = fund != "CASH" and not (account["omission_start"] <= row["month"] <= account["omission_end"])
        old_sale = i > 0 and monthly[i-1]["sale_date"] == monthly[i-1]["end_day"]
        entry = 4 if old_sale else 1
        purchase_day = days[entry - 1][0] if row["buys"] else ""
        disposal_day = days[-1 if is_fund else 0][0] if row["sales"] else ""
        buy = sale = exposure = locked_cash = ZERO
        locked = 0
        path = []
        for j, (day, prices) in enumerate(days, start=1):
            exposure += holdings
            if not holdings and j <= 4 and (old_sale or (j > 1 and disposal_day == days[0][0])):
                locked_cash += cash
                locked += 1
            if fund != "CASH":
                price = prices[fund]
                if holdings:
                    if not (scenario == "flat_gap" and i >= 61 and j <= 4):
                        holdings *= price / previous
                    if scenario == "gap_down" and i == 61 and j == 1:
                        holdings *= D("0.90")
                previous = price
            if day == purchase_day:
                buy = (cash - fee) / (1 + rate)
                holdings += buy
                cash = ZERO
            if day == disposal_day:
                sale = holdings if row["full_sales"] else (row["allocated"] + fee) / (1 - rate)
                holdings -= sale
                cash += sale * (1 - rate) - fee
                if abs(cash - row["allocated"]) < TINY:
                    cash = row["allocated"]
            path.append((cash + holdings * (1 - rate) - (fee if holdings else ZERO), day))
        minimum, chained_when = min(path)
        when = chained_when
        # Returning to the exact same archived quote without any intervening
        # trade gives exactly the same liquidation value. A ratio chain can
        # leave a residual many orders of magnitude below the last cent.
        if fund != "CASH":
            quotes = {stamp: quotes[fund] for stamp, quotes in days}
            for value, date in path:
                if date >= chained_when:
                    break
                if quotes[date] != quotes[chained_when]:
                    continue
                if any(date < event <= chained_when for event in (purchase_day, disposal_day)):
                    continue
                if scenario == "flat_gap" and i >= 61 and date < days[3][0]:
                    continue
                assert abs(value - minimum) < TINY
                when = date
                row["_tie"] = dict(**dict(zip(KEY, case)), n=i+1, month=row["month"], first=when,
                                   chained=chained_when, absolute_residual=str(abs(value-minimum)),
                                   identical_archived_price=1, intervening_trades=0,
                                   constant_price_adjustment=1)
                break
        cash += row["deposit"] - row["allocated"]
        assert abs(path[-1][0] + row["deposit"] - row["allocated"] - row["closing"]) < TINY
        assert abs(buy + sale - row["turnover"]) < TINY
        released_from = ""
        if row["released"]:
            released_from = monthly[i - (2 if scenario == "delay" else 1)]["last_session"]
        row.update(start_day=days[0][0], end_day=days[-1][0], target=fund if is_fund else "CASH",
                   release_from=released_from, mix_available=row["external_spent"] + row["released"],
                   gap_allocated=BILL * row["spending"] - row["external_spent"] - row["allocated"],
                   buy_date=purchase_day, sale_date=disposal_day, buy_gross=buy, sale_gross=sale,
                   invested_close=holdings, cash_close=cash, held_sessions=row["holding_days"],
                   idle_sessions=len(days)-row["holding_days"], awaiting_reentry_sessions=locked,
                   idle_dollar_sessions=row["idle_open"], awaiting_reentry_dollar_sessions=locked_cash,
                   exposure_dollar_sessions=exposure,
                   monthly_principal_gap=max(ZERO, row["supplied"] - row["deposit"] - minimum),
                   min_daily_value=minimum, min_daily_day=when)
    spends = monthly[60:]
    releases = [r["release_day"] for r in spends if r["released"]]
    missed = [r["month"] for r in spends if r["gap_allocated"] > 0]
    late = [r["month"] for r in spends[1:] if r["gap_available"] > 0]
    peak_gap = max(monthly, key=lambda r: r["monthly_principal_gap"])
    peak_rolling_idx = [r["month"] for r in monthly].index(account["best_rolling_end"])
    assert abs(peak_gap["monthly_principal_gap"] - account["max_below_principal"]) < TINY
    # The frozen independent file records the first short receipt. The lead's
    # first_short is the first short allocation, a different event.
    account.update(idle_from=account["omission_start"], idle_to=account["omission_end"],
                   best_rolling_start=monthly[peak_rolling_idx-11]["month"],
                   drawdown_high="initial" if account["peak"] == "opening" else account["peak"],
                   drawdown_low=account["trough"],
                   max_gap_date=peak_gap["min_daily_day"] if peak_gap["monthly_principal_gap"] else "",
                   spend_max_below_principal=max(r["monthly_principal_gap"] for r in spends),
                   spend_months_below=sum(r["closing"] < r["supplied"] - D("0.000000001") for r in spends),
                   accumulation_gain=sum(r["gain"] for r in monthly[:60]),
                   spending_negative=sum(r["gain"] < 0 for r in spends),
                   first_short=missed[0] if missed else "", first_short_after_start=late[0] if late else "",
                   first_release=releases[0] if releases else "", last_release=releases[-1] if releases else "",
                   allocated_shortfall=sum(r["gap_allocated"] for r in spends),
                   opening_wealth_used=min(account["allocated"], account["opening_wealth_used"]),
                   phase_gain_less_allocations=account["spending_phase_gain"] - account["allocated"],
                   accumulation_fees=sum(r["fees"] for r in monthly[:60]),
                   spending_fees=sum(r["fees"] for r in spends),
                   spend_idle_dollar_sessions=sum(r["idle_dollar_sessions"] for r in spends))
    for name in ("sale_gross", "buy_gross", "held_sessions", "idle_sessions", "awaiting_reentry_sessions",
                 "idle_dollar_sessions", "awaiting_reentry_dollar_sessions", "exposure_dollar_sessions"):
        account[name] = sum(r[name] for r in monthly)


def pair_rows(accounts):
    grouped = []
    for k, p in accounts.items():
        if k[-1] != "partial":
            continue
        f = accounts[k[:-1] + ("full",)]
        change = lambda field: p[field] - f[field]
        neutral = restored = ""
        if k[-2] == "base" and k[:4] + ("flat_gap", "full") in accounts:
            neutral = accounts[k[:4] + ("flat_gap", "partial")]["gain"] - accounts[k[:4] + ("flat_gap", "full")]["gain"]
            restored = change("gain") - neutral
        grouped.append(dict(**dict(zip(KEY[:-1], k[:-1])),
                            full_gain=f["gain"], partial_gain=p["gain"], gain_difference=change("gain"),
                            full_fees=f["fees"], partial_fees=p["fees"], fees_saved=-change("fees"),
                            gap_gross_difference=change("gross_gap"), other_gross_difference=change("gross_other"),
                            neutralized_gap_difference=neutral, restored_gap_effect=restored,
                            final_cash_difference=change("final_cash"), allocation_difference=change("allocated"),
                            full_bills=f["full_available"], partial_bills=p["full_available"],
                            bill_count_difference=change("full_available"),
                            full_shortfall=f["available_shortfall"], partial_shortfall=p["available_shortfall"],
                            shortfall_reduction=-change("available_shortfall"),
                            full_drawdown=f["drawdown"], partial_drawdown=p["drawdown"],
                            drawdown_reduction=-change("drawdown"), additional_holding_sessions=change("held_sessions"),
                            full_spend_deficit=f["spend_max_below_principal"],
                            partial_spend_deficit=p["spend_max_below_principal"],
                            full_principal_deficit_end=f["ending_below_supplied"],
                            partial_principal_deficit_end=p["ending_below_supplied"],
                            spending_months=f["spending_months"], omitted_from=f["idle_from"], omitted_to=f["idle_to"]))
    return grouped


def break_rows(monthly, breaks):
    groups = defaultdict(list)
    for r in breaks:
        case = tuple(r[k] for k in KEY)
        m = monthly[case][r["n"]-1]
        after = m["invested_close"]
        r.update(next_fourth=monthly[case][r["n"]]["fourth_session"], before_gross=after + m["sale_gross"],
                 retained_gross=after, repurchased_gross=after * r["break_even_ratio"])
        groups[case[:-1]].append(r)
    summary = []
    for key, rows in groups.items():
        basis = [(r["break_even_ratio"] - 1) * 10000 for r in rows]
        benefits = [r["partial_advantage"] for r in rows]
        worst, best = rows[benefits.index(min(benefits))], rows[benefits.index(max(benefits))]
        summary.append(dict(**dict(zip(KEY[:-1], key)), intervals=len(rows), lower_bp=min(basis),
                            median_bp=median(basis), upper_bp=max(basis), partial_better=sum(v > 0 for v in benefits),
                            full_better=sum(v < 0 for v in benefits), tied=sum(v == 0 for v in benefits),
                            worst_fourth=worst["next_fourth"], worst_advantage=worst["partial_advantage"],
                            worst_move=worst["actual_ratio"] - 1, best_fourth=best["next_fourth"],
                            best_advantage=best["partial_advantage"], best_move=best["actual_ratio"] - 1))
    return summary


def extended(accounts, monthly, breaks):
    calendar = days_by_month()
    blocks = []
    for case, report in accounts.items():
        extra(case, report, monthly[case], calendar)
        if (case[0] == "2017-01" and case[1] != "CASH" and case[3:5] == ("standard", "base")
                and case[-1] != "retain"):
            blocks.append(dict(fund=case[1], contribution=case[2], basis=case[-1],
                               start=report["best_rolling_start"], end=report["best_rolling_end"],
                               gain=report["best_rolling_gain"]))
    return dict(Pairs=pair_rows(accounts), Thresholds=break_rows(monthly, breaks), Blocks=blocks)
