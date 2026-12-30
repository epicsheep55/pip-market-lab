"""PIP-285. Offline reproduction on public, filed observations. Python 3.12."""
from __future__ import annotations

import argparse
import calendar
import csv
import hashlib
import io
import json
from datetime import date
from decimal import Decimal as D, getcontext
from itertools import accumulate
from pathlib import Path

getcontext().prec = 40
HERE = Path(__file__).resolve().parent
START = D(40000)
PAY = D(4000)
RATE_ROUND = D("0.005") / 100
UNIT_ROUND = D("0.5")
COSTS = (0, 10, 50)
SWITCH = 15
CASH = "cash"
BASKET = "equal"
DROP = "exclude_first_winner"
FOLLOW = "basket_then_filed_winner"
WAIT = "cash_then_filed_winner"
SOURCES = (
    "Freeze.txt", "Protocol.md", "PathProtocol.md", "LimitProtocol.md",
    "LimitExtension.md", "opening/Roster.csv", "returns/Returns.csv",
    "Levels2024.csv", "Levels2025.csv", "Sources.csv", "analyze.py", "PayoutScreen.md", "Signal.csv",
)


def require(test, reason):
    if not test:
        raise ValueError(reason)


def digest(name):
    return hashlib.sha256((HERE / name).read_bytes()).hexdigest()


def csv_rows(name):
    with (HERE / name).open("r", encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def keyed(name, key="ticker"):
    rows = csv_rows(name)
    by_key = {r[key]: r for r in rows}
    require(len(rows) == len(by_key) and all(by_key), f"duplicate or empty key in {name}")
    return by_key


def q(value, digits=2):
    return float(round(value, digits))


def serial(obj):
    if isinstance(obj, D):
        return q(obj, 6)
    raise TypeError(obj)


def csv_bytes(rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: round(v, 6) if isinstance(v, D) else v for k, v in row.items()})
    return buffer.getvalue().encode("utf-8")


def json_bytes(data):
    return (json.dumps(data, ensure_ascii=False, indent=2, default=serial, allow_nan=False) + "\n").encode("utf-8")


def tidy_date(m):
    y, offset = divmod(2023 * 12 + 9 + m, 12)
    return date(y, offset + 1, calendar.monthrange(y, offset + 1)[1]).isoformat()


DATES = [tidy_date(m) for m in range(25)]


def load_data():
    for record in (HERE / "Freeze.txt").read_text(encoding="utf-8-sig").splitlines():
        _, hash_value, name = record.split()
        require(digest(name).upper() == hash_value, f"protocol changed: {name}")
    roster = keyed("opening/Roster.csv")
    tickers = sorted(roster)
    require(len(tickers) == 16 and "OARK" not in roster and "SQY" in roster, "check roster")
    for ticker, r in roster.items():
        require(r["known_by_prior_close"] == "yes" and r["inception"] <= "2023-10-30",
                f"unknown or late start: {ticker}")
    annual = keyed("returns/Returns.csv")
    tables = keyed("Sources.csv", "opening_ticker")
    require(tables.keys() == annual.keys() == roster.keys(), "unexpected or missing investment")
    levels = keyed("Levels2025.csv", "date")
    before = keyed("Levels2024.csv", "date")
    require(list(levels) == DATES and list(before) == DATES[:13], "incomplete or unordered months")
    require(all(r == levels[d] for d, r in before.items()), "a date or level was revised")
    require(all(set(r) == set(tickers) | {"date"} for r in levels.values()), "missing or extra column")
    chart = {t: [D(r[t]) for r in levels.values()] for t in tickers}
    require(all(v > 0 for row in chart.values() for v in row), "revisit zero level or liquidation")
    annual_rates = {}
    filed_first = {}
    checked = []
    for t in tickers:
        require(tables[t]["fy2024_ticker"] == t and
                tables[t]["fy2025_ticker"] == ("XYZY" if t == "SQY" else t), f"alias issue: {t}")
        require(annual[t]["nav24"] != "" and annual[t]["nav25"] != "", f"unpriced: {t}")
        annual_rates[t] = (D(annual[t]["nav24"]) / 100, D(annual[t]["nav25"]) / 100)
        filed_first[t] = D(tables[t]["fy24_annual_nav_pct"]) / 100
        for col, year in enumerate((24, 25)):
            start, end = chart[t][12 * col], chart[t][12 * col + 12]
            ret = annual_rates[t][col]
            official = D(tables[t][f"fy{year}_annual_nav_pct"]) / 100
            require(official == ret, f"annual report conflict: {t} {year}")
            lo = (end - UNIT_ROUND) / (start + UNIT_ROUND) - 1
            hi = (end + UNIT_ROUND) / (start - UNIT_ROUND) - 1
            agrees = lo <= ret + RATE_ROUND and hi >= ret - RATE_ROUND
            checked.append(dict(ticker=t, year=2000 + year, nav_pct=ret * 100,
                                level_start=start, level_end=end, ratio_pct=(end/start - 1) * 100,
                                low_pct=lo * 100, high_pct=hi * 100,
                                gap_bps=(end/start - 1 - ret) * 10000, rounding_consistent=agrees))
            require(agrees, f"check annual rounding: {t} {year}")
    market = {t: [annual[t][f"market{yr}"] for yr in (24, 25)] for t in tickers}
    require(not all(all(values) for values in market.values()), "add complete market sensitivity")
    return tickers, annual_rates, chart, filed_first, checked, sum(bool(v) for pair in market.values() for v in pair)


def highest(values):
    return min(values, key=lambda t: (-values[t], t))


def average(values):
    vals = list(values)
    return sum(vals, D(0)) / len(vals)


def annual_pairs(rates, fee, winner, rounding=D(0)):
    scale = START * (1 - fee) ** 2
    pairs = {}
    for t, (r1, r2) in rates.items():
        a = scale * (1 + r1 + rounding)
        pairs[t] = (a, a * (1 + r2 + rounding))
    for k, names in ((BASKET, list(rates)), (DROP, [t for t in rates if t != winner])):
        pairs[k] = tuple(average(pairs[t][i] for t in names) for i in (0, 1))
    pairs[CASH] = (START, START)
    return pairs


def annual_row(key, marks, bps):
    a, b = marks
    return dict(bps_side=bps, choice=key, m12=a, m24=b, first_gain=a - START, second_gain=b - a,
                total_gain=b - START, first_mean=(a - START) / 12, second_mean=(b - a) / 12,
                total_mean=(b - START) / 24, hit_first=a >= START + 12 * PAY,
                hit_second=b - a >= 12 * PAY, hit_total=b >= START + 24 * PAY)


def annual_review(rates, bps, winner):
    fee = D(bps) / 10000
    pairs = annual_pairs(rates, fee, winner)
    rows = [annual_row(k, v, bps) for k, v in pairs.items()]
    second_winner = highest({t: pair[1] for t, pair in rates.items()})
    best_hold = highest({t: pairs[t][1] for t in rates})
    top_second = highest({t: pairs[t][1] - pairs[t][0] for t in rates})
    first_amt = pairs[winner][0]
    final_oracle = first_amt * (1 - fee) ** (0 if second_winner == winner else 2) * (1 + rates[second_winner][1])
    oracle = annual_row(f"hindsight:{winner}_to_{second_winner}", (first_amt, final_oracle), bps)
    others = pairs[DROP][0]
    weight = (START + 12 * PAY - others) / (first_amt - others)
    best_other = max(pairs[t][0] for t in rates if t != winner)
    minimum_weight = (START + 12 * PAY - best_other) / (first_amt - best_other)
    require(0 < weight <= 1, "first-year concentration is not an interior threshold")
    require(abs(weight * first_amt + (1 - weight) * others - (START + 12 * PAY)) < D("1e-20"),
            "concentration mismatch")
    optimistic = annual_pairs(rates, fee, winner, RATE_ROUND)
    # All recorded first-year multipliers are positive. For a second-year
    # loss, an upper bound uses the lower first-year multiplier instead.
    best_second_up = max([D(0)] + [
        START * (1-fee)**2 * (1+r1 + (RATE_ROUND if r2 + RATE_ROUND >= 0 else -RATE_ROUND))
        * (r2 + RATE_ROUND) for r1, r2 in rates.values()
    ])
    details = {row["choice"]: row for row in rows}
    stats = dict(
        annual_rows=details, perfect_annual_switch=oracle, first_winner=winner,
        second_rate_winner=second_winner, best_held=best_hold, second_dollar_winner=top_second,
        required_weight_winner_pct=100 * weight,
        required_weight_even_with_best_other_pct=100 * minimum_weight,
        any_fixed_mix_both_annual_targets_ruled_out=best_second_up < 12 * PAY,
        any_fixed_mix_24_month_total_ruled_out=max(v[1] for v in optimistic.values()) < START + 24 * PAY,
        rounding_favorable_best_second_gain=best_second_up,
        rounding_favorable_best_final=max(v[1] for v in optimistic.values()),
        hit_counts={key: sum(details[t][key] for t in rates) for key in ("hit_first", "hit_second", "hit_total")},
        losing_names={key: [t for t in rates if details[t][key] < 0] for key in ("first_gain", "second_gain", "total_gain")},
        first_year_winner_gain_in_basket=(first_amt - START) / len(rates),
        first_year_winner_pct_of_basket_gain=100 * (first_amt - START) / len(rates) / (pairs[BASKET][0] - START),
        second_year_open_required_for_winner=12 * PAY / rates[winner][1],
    )
    return rows + [oracle], stats


def chart_paths(chart, fee, winner, rounding=D(0)):
    k = START * (1 - fee) ** 2
    paths = {t: [START] + [k * (v + rounding) / (x[0] - rounding) for v in x[1:]] for t, x in chart.items()}
    for key, tickers in ((BASKET, list(chart)), (DROP, [t for t in chart if t != winner])):
        paths[key] = [average(paths[t][m] for t in tickers) for m in range(25)]
    paths[CASH] = [START] * 25
    return paths


def drawdown(series):
    peak = series[0]
    low = D(0)
    when = 0
    for i, value in enumerate(series):
        peak = max(peak, value)
        if value / peak - 1 < low:
            low, when = value / peak - 1, i
    return dict(pct=100 * low, date=DATES[when] if when else None)


def month_stats(series, start, stop):
    changes = {DATES[m]: series[m] - series[m-1] for m in range(start + 1, stop + 1)}
    worst = min(changes, key=changes.get)
    best = max(changes, key=changes.get)
    return dict(first_end=DATES[start + 1], last_end=DATES[stop], final=series[stop],
                net=series[stop] - series[start], mean=(series[stop] - series[start]) / (stop - start),
                hits=sum(x >= PAY for x in changes.values()), losses=sum(x < 0 for x in changes.values()),
                worst_date=worst, worst=changes[worst], best_date=best, best=changes[best])


def all_month_stats(series):
    return dict(first=month_stats(series, 0, 12), next=month_stats(series, 12, 24),
                terminal=month_stats(series, 0, 24), months13_16=month_stats(series, 12, 16),
                months17_24=month_stats(series, 16, 24), post_filing=month_stats(series, SWITCH, 24),
                m16=series[16], max_drawdown=drawdown(series))


def delayed_paths(paths, chart, bps, choice):
    fee = D(bps) / 10000
    # The comparison at 31 January is pre-switch and already net of a hypothetical
    # sale on each dollar. Only the portion routed into a new holding gets
    # a further buy and sell. The first post-switch month carries those costs.
    before = paths[BASKET][SWITCH]
    kept = paths[choice][SWITCH] / len(chart)
    basis = kept + (before - kept) * (1 - fee) ** 2
    from_basket = paths[BASKET][:SWITCH+1] + [basis * level / chart[choice][SWITCH]
                                               for level in chart[choice][SWITCH+1:]]
    from_cash = paths[CASH][:SWITCH+1] + [START * (1 - fee)**2 * level / chart[choice][SWITCH]
                                           for level in chart[choice][SWITCH+1:]]
    return from_basket, from_cash, dict(
        bps_side=bps, choice=choice, before=before, retained_in_choice=kept, estimated_cost=before - basis,
        nine_month_gain=from_basket[-1] - before, nine_month_hit=from_basket[-1] - before >= PAY * 9,
        year_two_gain=from_basket[-1] - from_basket[12], final=from_basket[-1],
        from_cash_gain=from_cash[-1] - START,
    )


def sales(series, key, bps, preserve):
    # Express the whole holding at net liquidation value throughout.
    # Pro rata sale of x net then reduces mark by x rather than x plus another fee.
    rows = []
    fraction = D(1)
    for m in range(1, 25):
        available = fraction * series[m]
        paid = min(PAY, max(D(0), available - (START if preserve else 0)))
        remaining = available - paid
        fraction = remaining / series[m]
        rows.append(dict(bps_side=bps, choice=key, only_surplus=preserve, date=DATES[m],
                         before=available, paid=paid, missed=PAY - paid, remaining=remaining,
                         remaining_pct=100 * fraction, below_open=remaining < START))
    def stats(count):
        part = rows[:count]
        total = sum(r["paid"] for r in part)
        remaining = part[-1]["remaining"]
        return dict(paid=total, missed=count * PAY - total, ending=remaining, full=sum(r["paid"] == PAY for r in part),
                    monthly_avg=total/count, profit=total + remaining - START, total_value=total + remaining,
                    principal_gap=max(D(0), START - remaining), months_below=sum(r["below_open"] for r in part),
                    min_value=min(r["remaining"] for r in part),
                    first_short=next((r["date"] for r in part if r["paid"] < PAY), None),
                    exhausted=next((r["date"] for r in part if r["remaining"] == 0), None))
    totals = {f"m{count}": stats(count) for count in (12, 16, 24)}
    totals["year_two"] = dict(paid=totals["m24"]["paid"] - totals["m12"]["paid"],
                              full=totals["m24"]["full"] - totals["m12"]["full"])
    return rows, totals


def maximum_payout(marks, horizon, target):
    return (1 - target / marks[horizon]) / sum(D(1) / marks[m] for m in range(1, horizon + 1))


def limits(chart, bps, winner, favorable):
    paths = chart_paths(chart, D(bps)/10000, winner, UNIT_ROUND if favorable else D(0))
    candidates = sorted(chart) + [CASH]
    best = [highest({k: paths[k][m] for k in candidates}) for m in range(1, 25)]
    envelope = [START] + [paths[name][m] for m, name in enumerate(best, 1)]
    running = list(accumulate(envelope, max))
    all_rows, proof = [], []
    for m in range(1, 25):
        peak = running[m]
        when = envelope.index(peak)
        proof.append(dict(bps_side=bps, favorable=favorable, date=DATES[m], best_on_date=best[m-1],
                          best_on_date_value=envelope[m], best_to_date=best[when-1] if when else CASH,
                          best_to_date_when=DATES[when], best_to_date_value=peak,
                          initial_for_4000_on_date=START * PAY / envelope[m],
                          initial_for_4000_with_early_sale=START * PAY / peak,
                          initial_for_terminal_principal_with_early_sale=START * START / peak))
    for n in (12, 16, 24):
        for terminal in (START, D(0)):
            for timing, marks in (("due", envelope), ("early", running)):
                bound = maximum_payout(marks, n, terminal)
                capital = START * (sum(PAY / x for x in marks[1:n+1]) + terminal / marks[n])
                # Verify the liability-by-liability purchase allocation at the bound.
                required = START * sum((bound + (terminal if m == n else 0)) / marks[m]
                                       for m in range(1, n+1))
                require(abs(required - START) < D("1e-20"), "tranche identity failed")
                comparisons = {t: maximum_payout(paths[t], n, terminal) for t in candidates + [BASKET, DROP]}
                require(max(comparisons.values()) <= bound, "single path exceeds bound")
                all_rows.append(dict(
                    bps_side=bps, favorable=favorable, horizon=n, terminal_dollars=terminal,
                    timing=timing, monthly_ceiling=bound,
                    initial_for_4000=capital, shortfall_initial=capital - START, excludes_4000=bound < PAY,
                    basket_constant=maximum_payout(paths[BASKET], n, terminal),
                    first_winner_constant=maximum_payout(paths[winner], n, terminal),
                ))
    return all_rows, proof


def payout_screen(names, rates, chart, winner):
    published = keyed("Signal.csv")
    require(set(published) == set(names), "missing signal evidence")
    signals = {k: D(v["distribution_pct"]) for k, v in published.items() if v["distribution_pct"] != ""}
    require(len(signals) == 12, "check missing distribution rates")
    require(D(published["JPMO"]["sec_yield_pct"]) == 0 and signals["JPMO"] > 0,
            "distribution and SEC yield are different observations")
    high = sorted(signals, key=lambda t: (-signals[t], t))
    low = sorted(signals, key=lambda t: (signals[t], t))
    groups = {"highest": high[:1], "top_three": high[:3], "bottom_three": low[:3],
              "rated": high, "all": names}
    figures, ledgers = [], []
    for bps in COSTS:
        fee = D(bps) / 10000
        pairs = annual_pairs(rates, fee, winner)
        paths = chart_paths(chart, fee, winner)
        for label, group in groups.items():
            a, b = [average(pairs[t][m] for t in group) for m in (0, 1)]
            series = [average(paths[t][m] for t in group) for m in range(25)]
            stats = all_month_stats(series)
            headline = average(signals[t] for t in group) if label != "all" else None
            first = stats["first"]
            last = stats["next"]
            figures.append(dict(
                **annual_row(label, (a, b), bps), names=" ".join(group), m16=series[16],
                headline_rate_pct=headline, naive_annual_amount=START * headline / 100 if headline is not None else None,
                first_losing_months=first["losses"], second_losing_months=last["losses"],
                first_hit_months=first["hits"], second_hit_months=last["hits"],
                worst_month=stats["terminal"]["worst_date"], worst_change=stats["terminal"]["worst"],
                best_month=stats["terminal"]["best_date"], best_change=stats["terminal"]["best"],
                max_drawdown_pct=stats["max_drawdown"]["pct"], trough_date=stats["max_drawdown"]["date"],
                peak_date=DATES[series.index(max(series))], minimum_date=DATES[series.index(min(series))],
            ))
            for m in range(1, 25):
                ledgers.append(dict(bps_side=bps, group=label, date=DATES[m], mark=series[m],
                                    change=series[m] - series[m-1]))
    report = dict(rank_order=high, unranked=sorted(set(names) - set(signals)),
                  initial_winner_rank=1 + high.index(winner) if winner in high else None,
                  base=[r for r in figures if r["bps_side"] == 10])
    return figures, ledgers, report


def conflicting_cell(rates, winner):
    # Alternate transcription from the later unaudited April 2026 filing.
    require(rates["NFLY"][0] == D("0.6343"), "source changed")
    changed = {**rates, "NFLY": (D("0.6443"), rates["NFLY"][1])}
    original = annual_pairs(rates, D("0.001"), winner)[BASKET]
    alternative = annual_pairs(changed, D("0.001"), winner)[BASKET]
    return dict(original_pct=D("63.43"), alternate_pct=D("64.43"), first_shift=alternative[0] - original[0],
                final_shift=alternative[1] - original[1], changed_row=annual_row("alternate_NFLY", alternative, 10),
                winner_unchanged=highest({t: pair[0] for t, pair in changed.items()}) == winner)


def all_scores():
    names, rates, chart, filed, audit, market_points = load_data()
    winner = highest({t: pair[0] for t, pair in rates.items()})
    leader = highest(filed)
    require(leader == winner, "filed and revised winners diverge, separate the delayed rule")
    annual, monthly, switches, payments, caps, proof, detailed = [], [], [], [], [], [], {}
    for bps in COSTS:
        fee = D(bps) / 10000
        aastack, ar = annual_review(rates, bps, winner)
        annual.extend(aastack)
        paths = chart_paths(chart, fee, winner)
        low = chart_paths(chart, fee, winner, -UNIT_ROUND)
        high = chart_paths(chart, fee, winner, UNIT_ROUND)
        possible = {}
        for t in names:
            rotation, wait, row = delayed_paths(paths, chart, bps, t)
            possible[t] = row["final"]
            switches.append({**row, "chosen_on_2025_01_31": t == leader})
            if t == leader:
                paths[FOLLOW], paths[WAIT] = rotation, wait
        earlier = paths[BASKET][SWITCH]
        summary = {}
        for key, series in paths.items():
            summary[key] = all_month_stats(series)
            for m in range(1, 25):
                # Rounding guard uses an adverse combination of current and
                # prior values. This deliberately overstates uncertainty.
                lower = low[key][m] - high[key][m-1] if key in low else ""
                upper = high[key][m] - low[key][m-1] if key in low else ""
                ambiguous = any(lower <= z <= upper for z in (D(0), PAY)) if key in low and key != CASH else ""
                monthly.append(dict(bps_side=bps, choice=key, date=DATES[m], mark=series[m],
                                    change=series[m] - series[m-1], hit=series[m] - series[m-1] >= PAY,
                                    loss=series[m] < series[m-1], conservative_delta_low=lower,
                                    conservative_delta_high=upper, loss_or_hit_uncertain=ambiguous))
        payouts = {}
        for key in (BASKET, winner, CASH):
            payouts[key] = {}
            for keep in (True, False):
                ledger, stats = sales(paths[key], key, bps, keep)
                payments.extend(ledger)
                payouts[key]["surplus" if keep else "draw"] = stats
        for favorable in (False, True):
            lim, plist = limits(chart, bps, winner, favorable)
            caps.extend(lim)
            proof.extend(plist)
        ranking = sorted(possible, key=lambda t: (-possible[t], t))
        detailed[str(bps)] = dict(
            annual=ar, months=summary,
            switch=dict(
                as_filed_winner=leader, before=earlier, from_basket_rank=ranking.index(leader) + 1,
                difference_from_hold=paths[FOLLOW][-1] - paths[BASKET][-1],
                best_in_hindsight=ranking[0], best_final=possible[ranking[0]], worst_in_hindsight=ranking[-1],
                worst_final=possible[ranking[-1]], nine_month_hits=sum(x-earlier >= 9*PAY for x in possible.values()),
            ), withdrawals=payouts,
        )
    base = detailed["10"]
    a = base["annual"]
    payout, payout_rows, payout_report = payout_screen(names, rates, chart, winner)
    cover = {"instruments": len(names), "annual_nav_returns": len(audit),
             "market_returns_available": market_points, "chart_levels": len(names)*25,
             "matching_prior_report_levels": len(names)*13, "unpriced_chart_levels": 0,
             "month_end_intervals": 24, "partial_months": 0,
             "annual_ratios_consistent_with_rounding": sum(r["rounding_consistent"] for r in audit),
             "largest_abs_chart_vs_annual_gap_bps": max(abs(r["gap_bps"]) for r in audit),
             "basket_uncertain_gain_or_loss_counts": sum(r["loss_or_hit_uncertain"] is True
                 for r in monthly if r["choice"] == BASKET and r["bps_side"] == 10),
             "hypothetical_opening_sleeves": len(names), "priced_broker_round_trips": 0,
             "completed_trades_verified": 0, "live_authority": False,
             "historical_nav_marks_only": True, "quoted_fills_available": 0}
    summary = dict(
        task="PIP-285", decision="Equal basket and delayed switch missed both annual increments. No income claim.",
        retrospective=True, start=DATES[0], end=DATES[-1], usd=START, goal_monthly_usd=PAY, cost_bps_each_side=10,
        original_tickers=names, known_example_before_testing="NVDY", coverage=cover,
        audited_nav_endpoints={k: a["annual_rows"][k] for k in (BASKET, DROP, winner, CASH)},
        winner_concentration_pct=a["required_weight_winner_pct"], single_name_hits=a["hit_counts"],
        minimum_concentration_even_with_best_other_pct=a["required_weight_even_with_best_other_pct"],
        single_name_losers=a["losing_names"], hindsight_switch=a["perfect_annual_switch"],
        zero_fee_optimistic_fixed_hold_upper={
            "second_year_gain": detailed["0"]["annual"]["rounding_favorable_best_second_gain"],
            "final": detailed["0"]["annual"]["rounding_favorable_best_final"]},
        chart_paths={k: base["months"][k] for k in (BASKET, DROP, winner, FOLLOW, WAIT)},
        adaptive=base["switch"], hypothetical_sales=base["withdrawals"],
        payout_rate_screen=payout_report, later_nfly_conflict=conflicting_cell(rates, winner),
        best_case_early_sales_zero_fee_optimistic_rounding=[
            r for r in caps if r["bps_side"] == 0 and r["favorable"] and r["timing"] == "early"],
        fee_sensitivity={s: {k: ds["annual"]["annual_rows"][k] for k in (BASKET, DROP, winner)}
                         for s, ds in detailed.items()},
        eight_usd_fractional_frictionless={
            "per_sleeve": D(8)/len(names),
            "m12": detailed["0"]["annual"]["annual_rows"][BASKET]["m12"] * 8/START,
            "m24": detailed["0"]["annual"]["annual_rows"][BASKET]["m24"] * 8/START,
            "access_confirmed": False},
        evidence_hashes={name: digest(name) for name in SOURCES},
    )
    return {"Summary.json": json_bytes(summary), "AllCases.json": json_bytes(detailed),
            "Annual.csv": csv_bytes(annual), "Months.csv": csv_bytes(monthly),
            "DelayedChoices.csv": csv_bytes(switches), "Withdrawals.csv": csv_bytes(payments),
            "PayoutScreen.csv": csv_bytes(payout), "PayoutMonths.csv": csv_bytes(payout_rows),
            "PaymentLimits.csv": csv_bytes(caps), "Tranches.csv": csv_bytes(proof),
            "Reconciliation.csv": csv_bytes(audit)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Create any missing result receipts")
    args = parser.parse_args()
    expected = all_scores()
    for name, content in expected.items():
        out = HERE / name
        if args.write and not out.exists():
            out.write_bytes(content)
        require(out.is_file() and out.read_bytes() == content, f"missing or conflicting output: {name}")
    print(f"Verified {len(expected)} result files, 16 opening funds, 32 fiscal returns, 24 consecutive months.")


if __name__ == "__main__":
    main()
