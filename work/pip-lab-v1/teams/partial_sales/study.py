"""Frozen PIP-282 matrix. Run with Python 3.12 -B from any directory."""
import csv
import io
import json
import sys
from datetime import datetime, timezone
from itertools import product
from statistics import median

from account import check, close, run
from checks import HERE, PIN, archive, artificial, compare_paths, digest, key, load, match_earlier, read, revision, validate

FUNDS = ("QQQ", "SPY", "IEF")
AMOUNTS = (0, 1000, 2000)
STARTS = ("2017-01", "2021-01")
COSTS = ("standard", "stress")
POLICIES = ("full", "partial")
STRESS = ("delay", "interruption", "gap_down", "flat_gap", "omit_full", "omit_partial")


def pack(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def render(rows):
    stream = io.StringIO()
    out = csv.DictWriter(stream, rows[0].keys(), lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    return stream.getvalue().encode("ascii")


def save(filename, raw):
    path = HERE / filename
    check(path.parent == HERE and path.resolve() == path, "unexpected output path")
    if not path.exists():
        with path.open("xb") as s:
            s.write(raw)
    check(read(path) == raw, "changed output " + filename)
    return digest(path)


def factor(accounts, interval_records):
    """The same data produce both cash-based and exposure-based attribution."""
    paired = []
    intervals = []
    for k, f in accounts.items():
        start, fund, amount, cost, scenario, policy = k
        if policy != "full":
            continue
        other = start, fund, amount, cost, scenario, "partial"
        p = accounts[other]
        label = dict(start=start, fund=fund, contribution=amount, cost=cost, scenario=scenario)
        gain = p["gain"] - f["gain"]
        cost_saved = f["fees"] - p["fees"]
        gap_effect = p["gross_gap"] - f["gross_gap"]
        other_effect = p["gross_other"] - f["gross_other"]
        close(gain, cost_saved + gap_effect + other_effect, "gross movement attribution")
        cash = p["final_cash"] - f["final_cash"]
        allocation = p["allocated"] - f["allocated"]
        close(cash + allocation, gain, "withdrawal versus terminal")
        bill_benefit = f["available_shortfall"] - p["available_shortfall"]
        close(bill_benefit, p["paid"] - f["paid"], "bill attribution")
        neutral_key = start, fund, amount, cost, "flat_gap"
        no_gap = with_gap = None
        if scenario == "base" and neutral_key + ("full",) in accounts:
            neutral_p = accounts[neutral_key + ("partial",)]
            neutral_f = accounts[neutral_key + ("full",)]
            no_gap = neutral_p["gain"] - neutral_f["gain"]
            with_gap = p["gain"] - neutral_p["gain"]
            close(gain, no_gap + with_gap, "counterfactual attribution")
        paired.append(dict(**label, full_gain=f["gain"], partial_gain=p["gain"], gain_difference=gain,
                           full_fees=f["fees"], partial_fees=p["fees"], fees_saved=cost_saved,
                           gap_gross_difference=gap_effect, other_gross_difference=other_effect,
                           neutralized_gap_difference=no_gap, restored_gap_effect=with_gap,
                           final_cash_difference=cash, allocation_difference=allocation,
                           full_bills=f["full_available"], partial_bills=p["full_available"],
                           bill_count_difference=p["full_available"] - f["full_available"],
                           full_shortfall=f["available_shortfall"], partial_shortfall=p["available_shortfall"],
                           shortfall_reduction=bill_benefit,
                           full_drawdown=f["drawdown"], partial_drawdown=p["drawdown"],
                           drawdown_reduction=f["drawdown"] - p["drawdown"],
                           additional_holding_sessions=p["held_sessions"] - f["held_sessions"],
                           full_spend_deficit=f["spend_max_below_principal"],
                           partial_spend_deficit=p["spend_max_below_principal"],
                           full_principal_deficit_end=f["ending_below_supplied"],
                           partial_principal_deficit_end=p["ending_below_supplied"],
                           spending_months=p["spending_months"], omitted_from=p["idle_from"], omitted_to=p["idle_to"]))
        if scenario == "base" and cost != "zero" and fund != "CASH":
            rows = [x for x in interval_records if key(x) == other]
            check(len(rows) == p["spending_months"] - 1, "paired intervals")
            thresholds = [(r["break_even_ratio"]-1)*10000 for r in rows]
            low = min(rows, key=lambda r: r["partial_advantage"])
            high = max(rows, key=lambda r: r["partial_advantage"])
            intervals.append(dict(**label, intervals=len(rows), lower_bp=min(thresholds),
                                  median_bp=median(thresholds), upper_bp=max(thresholds),
                                  partial_better=sum(x["partial_advantage"] > 0 for x in rows),
                                  full_better=sum(x["partial_advantage"] < 0 for x in rows),
                                  tied=sum(x["partial_advantage"] == 0 for x in rows),
                                  worst_fourth=low["next_fourth"], worst_advantage=low["partial_advantage"],
                                  worst_move=low["actual_ratio"] - 1, best_fourth=high["next_fourth"],
                                  best_advantage=high["partial_advantage"], best_move=high["actual_ratio"] - 1))
    return paired, intervals


def experiment():
    check(load(PIN)["inputs"] == validate(), "sealed inputs")
    synthetic = artificial()
    data, coverage = archive()
    accounts, ledgers, interval_records = {}, {}, []
    windows = []
    dates = list(data)

    def case(start, fund, amount, cost, scenario, policy):
        label = dict(start=start, fund=fund, contribution=amount, cost=cost, scenario=scenario, policy=policy)
        k = key(label)
        check(k not in accounts, "duplicate case")
        idle = []
        if scenario.startswith("omit_"):
            based_on = scenario[5:]
            ref = accounts[start, fund, amount, "standard", "base", based_on]
            ix = dates.index(ref["best_rolling_start"])
            idle = dates[ix:ix+12]
            check(len(idle) == 12 and idle[-1] == ref["best_rolling_end"], "year selection")
            if policy == "full" and cost == "standard":
                windows.append(dict(fund=fund, contribution=amount, basis=based_on, start=idle[0],
                                    end=idle[-1], gain=ref["best_rolling_gain"]))
        account, rows, crossings = run(data, label, idle)
        accounts[k], ledgers[k] = account, rows
        interval_records.extend(crossings)

    for args in product(STARTS, (*FUNDS, "CASH"), AMOUNTS, COSTS, ("base",), (*POLICIES, "retain")):
        case(*args)
    for args in product(STARTS[:1], FUNDS, AMOUNTS, COSTS, STRESS, POLICIES):
        case(*args)
    for args in product(STARTS[:1], FUNDS, AMOUNTS, ("zero",), ("base", "flat_gap"), POLICIES):
        case(*args)
    accounts_out = list(accounts.values())
    month_rows = [r for history in ledgers.values() for r in history]
    check((len(accounts_out), len(month_rows), len(interval_records)) == (396, 41688, 1044), "matrix dimensions")
    shared, original = match_earlier(accounts, ledgers)
    invariants = compare_paths(accounts, ledgers)
    pairs, crossings = factor(accounts, interval_records)
    check((len(pairs), len(crossings), len(windows)) == (174, 36, 18), "pair counts")
    base = [x for x in pairs if x["start"] == "2017-01" and x["scenario"] == "base" and
            x["cost"] == "standard" and x["fund"] != "CASH"]
    headline = [x for x in accounts_out if x["start"] == "2017-01" and x["fund"] == "QQQ" and
                x["contribution"] == 2000 and x["cost"] == "standard" and x["scenario"] == "base"]
    paths = [x for x in pairs if x["start"] == "2017-01" and x["fund"] == "QQQ" and x["contribution"] == 2000]
    receipts = {f: save(f, render(rows)) for f, rows in (
        ("Accounts.csv", accounts_out), ("Months.csv", month_rows), ("Pairs.csv", pairs),
        ("BreakEven.csv", interval_records), ("Thresholds.csv", crossings), ("Blocks.csv", windows),
        ("Original.csv", shared))}
    summary = dict(task="PIP-282", version=2, revision=revision(), status="Retrospective conditional illustration only",
                   decision="No dependable income or trading authority", authority="No real trading or account actions",
                   seal_sha256=digest(PIN), files=receipts, inputs=coverage, controls=original,
                   assumptions=dict(initial=40000, target=4000, saving_months=60, outside_net=list(AMOUNTS),
                                    transfer="Fourth session of following month except delay sensitivity",
                                    standard="1 USD plus 0.05% per ticket", stress="1 USD plus 0.20% per ticket",
                                    limitations=["No withdrawal reserve", "Fractional adjusted units at assumed closes",
                                                 "No tax, inflation, transfer fees, idle yield or currency conversion",
                                                 "Income, settlement, access and fills unverified"]),
                   synthetic_checks=synthetic, cross_checks=invariants,
                   cases=len(accounts), rows=len(month_rows), comparison_pairs=len(pairs),
                   daily_marks=sum(a["held_sessions"] + a["idle_sessions"] for a in accounts_out),
                   crossing_intervals=len(interval_records), distinct_earlier_prices=coverage["fund_session_values"],
                   shared_history=True, real_trades=0, unpriced_orders_in_simulation=0,
                   first_year_at_target=sum(a["first_12_gain"] >= 48000 for a in accounts_out),
                   completely_funded=sum(a["full_available"] == a["spending_months"] for a in accounts_out),
                   main= headline, sensitivity_pairs=paths,  standard_2017_pairs=base,
                   base_2017_outcomes=dict(
                        smaller_shortfall=sum(a["shortfall_reduction"] > .00001 for a in base),
                        larger_shortfall=sum(a["shortfall_reduction"] < -.00001 for a in base),
                        unchanged_shortfall=sum(abs(a["shortfall_reduction"]) < .00001 for a in base),
                        more_full_bills=sum(a["bill_count_difference"] > 0 for a in base),
                        fewer_full_bills=sum(a["bill_count_difference"] < 0 for a in base),
                        more_final_wealth=sum(a["final_cash_difference"] > .00001 for a in base),
                        lower_fees=sum(a["fees_saved"] > .00001 for a in base)))
    print("Summary SHA256", save("Summary.json", pack(summary)))
    print("PIP-271 checks", original)
    print("Cases", len(accounts), "rows", len(month_rows), "daily marks", summary["daily_marks"])
    print("Base pairs", summary["base_2017_outcomes"])
    for a in headline:
        print(a["policy"], {k: round(a[k], 4) for k in ("fees", "full_available", "final_cash",
              "gain", "average_gain", "spending_phase_gain", "drawdown", "worst_rolling_gain")})


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")
    if sys.argv[1:] == ["seal"]:
        check(not PIN.exists(), "already sealed")
        print(save("Seal.json", pack(dict(utc=datetime.now(timezone.utc).isoformat(), inputs=validate()))))
    else:
        check(not sys.argv[1:], "no arguments")
        experiment()
