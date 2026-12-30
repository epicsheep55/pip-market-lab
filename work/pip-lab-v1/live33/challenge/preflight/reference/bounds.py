"""PIP-470 prospective bounds on the agreed clock. No price or outcome inputs.

Six-hour grid labels D, D+6, ... through D+1+H consume floor((1+H)/6)+1
slots. That many labels must remain before a final midnight. Nonfinal
blocks may spill into the next block, but cannot reset the slot. Greedy
24-hour starts attain the joint bound when every gate and fill succeeds.
"""

from hashlib import sha256
from pathlib import Path
import json


LAB = Path(__file__).resolve().parents[4]
PROTOCOL = "e6dcdb6b89008d7ab7db1f6a44290746a4b1055e2873cef6a25443335f86a8f5"
CALENDAR = "9024aba2e51bd267f7e68d351aa324946760ad0c9657eaba2b7a140741ef56af"


def require(ok, description):
    if not ok:
        raise ValueError(f"Prospective clock mismatch: {description}")


def frozen(name, pin):
    with (LAB / name).open("rb") as stream:
        raw = stream.read(16384)
    require(len(raw) < 16384 and sha256(raw).hexdigest() == pin, name)
    return raw.decode("utf-8-sig")


def optimum(start, until, end, holds):
    """Maximize starts in [start, until) with scheduled exits strictly before end.

    Independent hourly dynamic program. Skip, or admit and resume strictly
    after the planned exit hour. Early stops and refusals cannot advance it.
    """
    best = [0] * (end + 1)
    for d in range(until - 1, start - 1, -1):
        best[d] = best[d + 1]
        if d % 6 == 0:
            for h in holds:
                exit_hour = d + 1 + h
                if exit_hour < end:
                    best[d] = max(best[d], 1 + best[exit_hour + 1])
    return best[start]


def verify():
    proposal = frozen("live33/ideas/next/Protocol.md", PROTOCOL)
    receipt = json.loads(frozen("live33/dataset/next/Prospective.json", CALENDAR))
    require(CALENDAR in proposal and "at least 25 decisions closed in all four arms" in proposal,
            "calendar linkage or count rule")
    require(receipt["status"] == "HOLD" and receipt["utc_first_date"] is None
            and not any(receipt["authority"].values()), "historical or live permission")
    c, rule = receipt["calendar"], receipt["clock"]
    holds = tuple(rule["permitted_hold_hours"])
    require(holds == (24, 72) and rule["scheduled_entry_open_hours_after_D"] == 1
            and rule["decision_minutes_after_D"] == 30 and not rule["extension_or_substitution"], "timing")
    require(c["decision_grid_utc_hours"] == [0, 6, 12, 18] and
            c["warmup_consecutive_hours"] == 168 and c["prior_bars_allowed"] == 0, "clock labels")
    blocks, span = c["consecutive_blocks"], 7 * 24 * c["weeks_per_block"]
    end, labels = blocks * span, span // 6
    require(blocks == 4 and span == 2184 and not c["reset_between_blocks"], "continuous blocks")
    require(end == 24 * c["decision_days"] == 6 * c["review_times"] == 8736 and
            c["hours_per_feed_symbol_including_warmup"] == end + 168 == 8904, "warmup outside blocks")
    require(c["unique_hourly_records"] == (end + 168) * len(receipt["feeds"]) * len(receipt["symbols"])
            == 124656, "required records")
    results = {}
    for hold in holds:
        width = (hold + 1) // 6 + 1
        spacing = 6 * width
        closed = labels // width
        carry = 1 + (labels - 1) // width
        global_max = (blocks * labels) // width
        allowed = holds if hold == 24 else (72,)
        local = [optimum(i * span, (i + 1) * span, end, allowed) for i in range(blocks)]
        require(local == [carry] * 3 + [closed], ("per-block bound", hold))
        require(optimum(0, span, span, allowed) == closed and
                optimum(0, end, end, allowed) == global_max, ("overall bound", hold))
        starts = list(range(0, end - 1 - hold, spacing))
        require(len(starts) == global_max and starts[-1] + 1 + hold < end, "attainment")
        require(all(b > a + 1 + hold for a, b in zip(starts, starts[1:])), "overlap")
        assigned = [sum(d // span == b for d in starts) for b in range(blocks)]
        require(assigned == local and min(assigned) >= 25, "simultaneous attainment")

        # Final-block labels only, measured relative to its start. The first
        # appointment is assumed sold in all four arms, as are the other 24.
        last = span - 25 * spacing
        require(last == (1434 if hold == 24 else 234), "latest first label")
        require(last + 24 * spacing + 1 + hold == span - 5, "last feasible expiry")
        require(optimum(last, span, span, allowed) == 25 and
                optimum(last + 6, span, span, allowed) == 24, "sharp one-label delays")
        require(optimum(0, 1, hold + 1, (hold,)) == 0 and
                optimum(0, 1, hold + 2, (hold,)) == 1, "strict final cutoff")
        results[str(hold)] = dict(reserved_labels=width, spacing_hours=spacing,
            isolated_13_week_max=closed, per_block=assigned, joint_max=global_max,
            arm_sale_row_ceiling=4 * global_max, first_label=starts[0], last_label=starts[-1],
            last_scheduled_exit=starts[-1] + 1 + hold,
            latest_eligible_grid_label=max(d for d in range(0, end, 6) if d + 1 + hold < end),
            final_block=dict(latest_first_D_for_25=last, latest_first_entry=last + 1,
                             first_D_allowing_only_24=last + 6, first_entry_allowing_only_24=last + 7,
                             last_expiry_for_25=last + 24 * spacing + 1 + hold))
    require(results["24"]["per_block"] == [73, 73, 73, 72] and
            results["72"]["per_block"] == [28, 28, 28, 28], "canonical bounds")
    # Distinct refused appointments, not a count of failed legs. One different
    # refusing arm on each date makes the account-vs-decision distinction explicit.
    refusal_cases = []
    for refusals in (3, 4):
        sold = [[True] * 4 for _ in range(28 - refusals)]
        sold += [[i != j for j in range(4)] for i in range(refusals)]
        by_arm = [sum(col) for col in zip(*sold)]
        qualified = sum(all(group) for group in sold)
        require(min(by_arm) == 27 and qualified == 28 - refusals, "wrong sample unit")
        refusal_cases.append(dict(hold=72, admissions=len(sold), refused_dates=refusals,
                                  closed_per_arm=by_arm, jointly_closed=qualified,
                                  count_threshold_met=qualified >= 25))
    return dict(warmup_hours=168, decision_hours=end, block_hours=span, labels_per_block=labels,
                maximum=results, joint_threshold_per_block=25, minimum_joint_total=100,
                minimum_arm_sales_necessary=400, refusal_cases=refusal_cases,
                protected_profit_also_required=True, fresh_sale_credit=0, status="HOLD")


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
