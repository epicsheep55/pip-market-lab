"""Independent arithmetic under explicitly conditional assumptions, unconnected to execution."""
from decimal import Decimal as D, localcontext, ROUND_CEILING
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PINS = {
    "Sources.json": "fd3c7e3194a8288782810255d2146824a54b34f5c195f58690a73f8eb33e4e6b",
    "reviewer/Excerpts.json": "0f065e0e72d33566f0966a847b743c40421ca5857f19748adc05287622b595b5",
    "reviewer/Arithmetic.json": "edb52f92c1c16151d5e37d1cd5d533747c177ebe50779ef82256c9c9775d390f"
}


def equal(a, b):
    if a != b:
        raise ValueError((a, b))


def root_gain(multiple, count):
    # Deliberately different approach from taking logs or fractional powers.
    lo, hi = D(1), max(multiple, D(2))
    for _ in range(164):
        middle = (lo + hi) / 2
        if middle ** count > multiple:
            hi = middle
        else:
            lo = middle
    factor = (lo + hi) / 2
    equal(abs(factor ** count - multiple) < D("1e-30"), True)
    return factor - 1


def fmt(m):
    return format(m, ".8f")


def slots(horizon):
    """R1 decision-grid illustration only. No overlapping positions or early stops."""
    prior_exit = -1
    count = 0
    for t in range(0, 72, 6):
        if prior_exit < t and t + 1 + horizon < 72:
            count += 1
            prior_exit = t + 1 + horizon
    return count


def calculations():
    files = {}
    for file, pin in PINS.items():
        raw = (HERE / file).read_bytes()
        equal(sha256(raw).hexdigest(), pin)
        files[file] = json.loads(raw)
    source = files["Sources.json"]
    checks = files["reviewer/Excerpts.json"]
    peer = files["reviewer/Arithmetic.json"]
    for name, date in (("comparison", "2026-11-25"), ("claim", "2026-12-06")):
        equal(source["public"][name]["sha256"], checks["excerpt_sha256"][date])
    post = source["public"]["claim"]
    extra = source["supplied_summary_only"]
    stages = post["day_open_close_usd"]
    balances = [D(stages[0][1])] + [D(row[2]) for row in stages]
    equal([str(v) for v in balances], checks["claimed_balances"])
    equal([D(row[1]) for row in stages], balances[:-1])
    n, hours = post["flips"], post["hours"]
    start, final = balances[0], balances[-1]
    ratio, net = final / start, final - start
    gain = root_gain(ratio, n)
    profits = [b - a for a, b in zip(balances[:-1], balances[1:], strict=True)]
    equal([str(v) for v in profits], checks["changes_no_outside_flows"])
    equal(sum(profits), net)
    day_three = fmt(profits[-1] * 100 / net)
    equal(day_three, checks["day_three_share_of_net_percent"])
    losses = extra["losing"]
    winners = n - losses
    biggest = D(extra["largest_win_usd"])
    least_wins = int((profits[-1] / biggest).to_integral_value(rounding=ROUND_CEILING))
    equal(least_wins, checks["minimum_day_three_winners_if_only_settled_trade_gains_and_largest_net_win_5127_68"])
    full_reinvest = peer["sequential_full_equity_net_of_all_costs"]
    equal(fmt(gain * 100), full_reinvest["required_geometric_percent_per_flip"])
    floor = root_gain(ratio, winners)
    equal(fmt(floor * 100),
          full_reinvest["winning_geometric_percent_strictly_above_if_11_negative_and_all_94_remaining_positive"])
    equal(100 * (ratio - 1), D(extra["return_percent"]))
    equal(fmt(net / n), peer["no_outside_cashflow"]["average_net_dollars_per_closed_flip"])
    equal(fmt(D(hours) * 60 / n), peer["no_outside_cashflow"]["mean_minutes_budget_per_flip"])
    equal(fmt(D(winners) * 100 / n), peer["if_no_flat_no_missing_and_11_losses_within_105"]["win_percent"])
    equal(fmt(100 * biggest / net), peer["no_outside_cashflow"]["largest_share_of_total_net_percent"])
    ticket = D("0.62")
    mean_fixed = fmt(100 * net / n / ticket)
    equal(mean_fixed, peer["hypothetical_fixed_62_cent_stake_only"]["mean_net_percent_of_ticket"])
    no_stop = {str(k): slots(k) for k in (12, 24, 48, 96)}
    equal(list(no_stop.values()), [4, 2, 1, 0])
    return {
        "evidence": PINS, "script_sha256": sha256(Path(__file__).read_bytes()).hexdigest(),
        "assumption": "Single self-funded $1 balance, no transfers, fully settled after all charges unless specified",
        "day_net_usd": [str(v) for v in profits],
        "day_multiples": [fmt(b/a) for a, b in zip(balances[:-1], balances[1:], strict=True)],
        "day_three_share_pct": day_three, "net_usd": str(net), "multiple": str(ratio),
        "percent_change": str((ratio - 1)*100), "average_net_per_flip_usd": fmt(net/n),
        "sequential_full_equity_geometric_rate_pct": fmt(gain*100),
        "rounded_old_40000_multiple_per_flip_pct": fmt(root_gain(D(40000), n)*100),
        "minutes_per_flip_if_serial": fmt(D(hours)*60/n),
        "minutes_per_flip_if_serial_seconds_component": fmt(D(hours)*3600/n - 41*60),
        "flips_daily_average": fmt(D(n)*24/hours), "flips_hourly_average": fmt(D(n)/hours),
        "extra_screenshot_assumptions": {
            "if_no_flats_and_11_losers": {"winners": winners, "win_rate_pct": fmt(D(winners)*100/n),
                "strict_geometric_winning_rate_lower_bound_full_reinvestment_pct": fmt(floor*100),
                "if_losers_each_lose_15pct_of_equity_winning_rate_pct": fmt(
                    root_gain(ratio / (D(".85")**losses), winners) * 100)},
            "if_largest_net_win_is_a_hard_bound": {"share_of_total_net_pct": fmt(biggest*100/net),
                "minimum_day_three_winners": least_wins},
            "rejected_to_flip_conversion": "Unavailable without common unit and distinct, complete decisions"},
        "incompatible_Pip_thought_experiments": {
            "equal_return_on_constant_10pct_equity_position_no_ceiling_pct_net": fmt(gain*1000),
            "mean_net_pct_of_constant_62c_ticket_same_dollar_gain": mean_fixed,
            "nominal_ticket_sum_usd": str(n * ticket), "r1_1dollar_cap_before_fees": "0.10",
            "r1_ticket_floor": "0.42", "r1_enters_with_one_dollar": False,
            "r1_grid_72h_slots": len(range(0, 72, 6)), "maximum_no_early_stop_sales_by_hold_hours": no_stop},
        "interpretation": "Arithmetic consistency and matched excerpts only. No money, trade or profitability verification."
    }


if __name__ == "__main__":
    equal(sys.argv[1:] in ([], ["--record"]), True)
    with localcontext() as ctx:
        ctx.prec = 72
        result = (json.dumps(calculations(), indent=2, sort_keys=True) + "\n").encode("ascii")
    destination = HERE / "Arithmetic.json"
    if sys.argv[1:]:
        with destination.open("xb") as out:
            out.write(result)
    equal(destination.read_bytes(), result)
    print("PASS", sha256(result).hexdigest())
