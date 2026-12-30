"""Public arithmetic and synthetic adversarial controls only. No vendor code."""
from pathlib import Path
import csv
import json
import math
import runpy
from datetime import datetime, timezone
from hashlib import sha256

base = Path(__file__).resolve().parent
m = runpy.run_path(str(base/"review.py"))
choose, play, compare, net, can = (m[n] for n in
                                   ("choose", "run_path", "peer_match", "net_micro", "can_start"))
names = tuple("ABCDEF")
def full(**kwargs):
    return {k: kwargs.get(k, -0.81) for k in names}


def synthetic():
    day = 86400
    # Intentionally disordered slots, one incomplete basket, and a later stronger buy.
    masked = full(C=.99)
    del masked["E"]
    bars = {2700: full(F=1), 0: masked, 900: full(B=math.nextafter(.25, 0)),
            1800: full(F=.25, C=.25), day: full(C=.251, A=math.nextafter(.251, 0)),
            day*2: full(), 4*day+85500: full(B=.55)}
    picks, counts = choose(bars, names, 0, 5*day)
    assert picks == [(1800, "C"), (day, "C")]
    assert counts["no_complete_slot"] == 1 and counts["no_eligible_buy"] == 2
    assert counts["selected_exact_tie"] == 1 and counts["selected_near_lower_runner_up"] == 1
    assert counts["late_full_buy_slots"] == 1 and counts["incomplete_slots_with_buy"] == 1
    assert counts["scores_just_below"] == 1 and counts["selected_at_threshold"] == 1
    neutral = {(t,s): (0., None) for t,_ in picks for s in names}
    history, result = play(picks, neutral, "standard")
    assert result["status"] == "complete" and history[0]["net"] == -8678
    assert net(0., "gross") == 0 and net(0., "stress") == -18585
    assert compare(picks, neutral, names)["selection_minus_mean_other"] == 0
    neutral[1800, "A"] = (None, 123.)
    assert compare(picks, neutral, names)["mean_other_net"] is None
    neutral[picks[0]] = (None, 300.)
    history, result = play(picks, neutral, "standard")
    assert history == [] and result["terminal"] is None and result["status"] == "unknown"
    assert can(6262000, "standard") and not can(6261999, "standard")
    assert can(6324000, "stress") and not can(6323999, "stress")
    # Sufficiently bad closes expire the next signal. No later outcomes supplied.
    trials = [(j*day,"B") for j in range(4)]
    history, result = play(trials, {r: (-50_000., 0.) for r in trials[:3]}, "standard")
    assert result["status"] == "capacity" and len(history) == 3
    assert result["terminal"] == 8_000_000 + sum(r["net"] for r in history)
    assert result["booked"]["at_least_15pct_down"] == 3


def verify():
    data = json.loads((base/"Totals.json").read_bytes())
    assert sha256((base/"Picks.csv").read_bytes()).hexdigest() == data["schedule_sha256"]
    assert sha256((base/"review.py").read_bytes()).hexdigest() == data["review_sha256"]
    with (base/"Picks.csv").open(encoding="utf-8") as f:
        picks = list(csv.DictReader(f))
    assert len(picks) == 912
    for i, row in enumerate(picks):
        t = int(row["timestamp"])
        assert t // 86400 == 19723 + i  # 2024-01-01 UTC plus i days
        assert t % 900 == 0 and datetime.fromtimestamp(t, tz=timezone.utc).date().isoformat() == row["date"]
    for (a,b) in m["WINDOWS"]:
        h = data[m["stamp"](a)]
        assert h["calendar"]["selected"] + h["calendar"]["no_complete_slot"] + h["calendar"]["no_eligible_buy"] == 456
        for key, fixed in [("gross", 0), ("standard", 6200), ("stress", 12400)]:
            account = h[key]
            z = account["booked"]
            assert z["fixed_cost"] == z["completed"] * fixed
            assert z["gross"] - z["variable_cost"] - z["fixed_cost"] == z["net"]
            assert 8000000 + z["net"] == z["settled_cash"]
            if account["status"] == "unknown":
                assert account["terminal"] is None and can(z["settled_cash"], key)
            else:
                assert z["settled_cash"] == account["terminal"]
                if account["status"] == "capacity":
                    assert not can(z["settled_cash"], key)
            assets = z["net_by_asset"]
            assert sum(assets.values()) == z["net"]
            assert z["net_excluding_best_asset"] == z["net"] - max(assets.values())
            assert z["net_excluding_best_sale"] == z["net"] - z["best_sale"]["net"]
        for k, p in [("first_100", "standard_peers_first_100"), ("booked","standard_peers_booked")]:
            pairs = h[p]
            if not pairs["missing_sets"]:
                assert pairs["selected_net"] == h["standard"][k]["net"]
                assert pairs["selection_minus_mean_other"] == (5*pairs["selected_net"] - pairs["sum_five_net"]) / 5
            else:
                assert pairs["selection_minus_mean_other"] is None


if __name__ == "__main__":
    synthetic()
    verify()
    print("Synthetic timing, ties, price gaps, fee floors, capacity and published arithmetic passed.")
