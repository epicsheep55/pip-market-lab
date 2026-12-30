"""Reconcile the original ledgers, the team's studies and the independent challenge."""
from datetime import datetime, timezone
from fractions import Fraction
from hashlib import sha256
from itertools import combinations
from pathlib import Path
from runpy import run_path
import json

HERE = Path(__file__).resolve().parent
study = run_path(str(HERE / "calendar_study.py"))
book, check, stamp = (study[x] for x in ("book", "verify", "timestamp"))
ARMS, PROTOCOL = study["load"]()
PINNED = {}


def read(name):
    content = (HERE / name).read_bytes()
    PINNED[name] = sha256(content).hexdigest()
    return json.loads(content)


def verify_calendar():
    local = read("Calendar.json")
    critic = read("process_critic/Recount.json")
    check(json.loads(json.dumps(study["study"]())) == local, "calendar regeneration")
    for group in study["GROUPS"]:
        ours, theirs = local[group], critic[group]
        for key in ("closed_by_period", "unresolved_by_period", "coverage",
                    "earlier_decisions_sold_on_or_after_boundary"):
            check(ours[key] == theirs[key], key)
        for l, r in zip(ours["by_arm"], theirs["by_arm"], strict=True):
            for first, second in (("arm", "arm"), ("closed_by_period", "closed_by_period"),
                                  ("original_full_net_micro_usd", "later_net_micro_usd"),
                                  ("original_stress_micro_usd", "stress_net_micro_usd"),
                                  ("original_passive_micro_usd", "later_SOL_control_micro_usd")):
                check(l[first] == r[second], f"{group} {l['arm']} {first}")
            check(l["unresolved"] == (r["unresolved_decision_day"] is not None), "missing exit")
    for period, values in critic["broad_later_vs_solana"].items():
        observed = local["broad_later_vs_solana"][period]
        check(all(observed[k] == v for k, v in values.items()), "matched times")
    return {"books": 24, "periods_per_book": 4, "all_calendar_comparisons": "matched"}


def reproduce_signal(group, reference, common, peer):
    # Recreate the three branches directly from pinned features, with explicit tie order.
    inputs = study["ROOT"] / "inputs"
    def get(ext):
        return study["pinned"](inputs / f"{group}.{ext}", PROTOCOL["sources"][group][ext])
    metadata = json.loads(get("json"))
    begin, end = [stamp(v+"-01") for v in PROTOCOL["periods"][group][2:]]
    signals = []
    for line in get("jsonl").splitlines():
        hour, _, values = json.loads(line)
        if not begin <= metadata["start"]+3600*hour < end:
            continue
        have = [(v, sym) for v, sym in zip(values, metadata["symbols"], strict=True) if v is not None]
        if len(have) < 4:
            signals.append((None, None, None))
            continue
        rising = sum(row[2] > 0 for row, _ in have)
        momentum = min([(-row[2], sym) for row, sym in have if min(row[1:3]) > 0],
                       default=(0, None))[1]
        reversion = min([(row[11], sym) for row, sym in have if row[11] <= -1.75 and row[9] < .4],
                        default=(0, None))[1]
        adaptive = None
        if rising*5 >= 3*len(have):
            adaptive = momentum
        if rising*5 <= 2*len(have):
            adaptive = min([(row[11], sym) for row, sym in have if row[11] < -1.75 and row[9] < .4],
                           default=(0, None))[1]
        signals.append((momentum, reversion, adaptive))
    n = min(book(ARMS, a, group)["audit"]["reviews"] for a in ARMS)
    initial = [(m, r, a) for m, r, a in signals[:n] if a is not None]
    check(all(a in (m, r) for m, r, a in initial), "unmatched selection")
    check(n == common["reviews"] and len(initial) == common["adaptive_choices"] ==
          peer["adaptive_signals_through_shortest_review_history"], "surviving signals")
    placebo = []
    for weeks in range(1, 5):
        shifted = sum(a is not None and a in signals[(i+weeks*28) % len(signals)][:2]
                      for i, (_, _, a) in enumerate(signals))
        placebo.append(shifted)
    check(placebo == [z["matched"] for z in reference["cyclic_control"]], "timing control")
    for label, source in (("openings", "adaptive_opens"), ("sale_paths", "adaptive_sale_paths")):
        for k in ("count", "matched"):
            check(peer[label][k] == reference[source][k], "actual records")
    return dict(common_reviews=n, common_adaptive_signals=len(initial),
                full_calendar_shifted_matches=placebo, shifted_comparison_is_descriptive=True)


def verify_peers():
    overlap = read("vote_overlap/Checks.json")
    short = read("vote_overlap/Censoring.json")
    result = read("control_basket/Results.json")
    ranks = read("control_basket/Checks.json")
    peers = read("process_critic/Peers.json")
    revision = read("change_guard/Checks.json")
    omission = read("change_guard/Counterexample.json")
    check(omission["omitted_loss_external_pin"]["check"]["state"] == "hold" and
          omission["omitted_loss_replaced_pin"]["check"]["state"] == "chronology_only" and
          omission["complete"]["synthetic_net_micro_usd"] == -100 and
          omission["omitted_loss_replaced_pin"]["synthetic_net_micro_usd"] == 200, "counterexample")
    checks, timestamps = {}, []
    for group in study["GROUPS"]:
        for arm in ARMS:
            b = book(ARMS, arm, group)
            timestamps.extend(t[0] for t in b["trades"])
            if b["unresolved"]:
                timestamps.append(b["unresolved"]["decision"])
        [full] = [s for s in overlap["strata"] if s["basket"] == group and s["phase"] == "later"]
        [shortened] = [s for s in short["shared_time_periods"] if s["basket"] == group and s["phase"] == "later"]
        checks[group] = reproduce_signal(group, full, shortened["shortest_twelve_period"],
                                         peers["overlaps"][group+"/later"])
        pre = {a: book(ARMS, a, group, "validation")["net"] for a in ARMS}
        post = {a: book(ARMS, a, group)["net"] for a in ARMS}
        leader = min(ARMS, key=lambda a: (-pre[a], a))
        p = peers["rankings"][group]
        check(leader == p["leader"] == result[group]["selected_id"], "lead choice")
        check(result[group]["later"]["net"] == post[leader] and
              result[group]["later_stress"]["net"] == book(ARMS, leader, group, case="stress")["net"],
              "leader results")
        testable = [(a, b) for a, b in combinations(ARMS, 2) if None not in (post[a], post[b])]
        stays = sum((pre[a]-pre[b])*(post[a]-post[b]) > 0 for a, b in testable)
        check(stays == p["preserved"] == result[group]["pair_orders"]["preserved"] and
              len(testable) == p["known_pairs"] and
              p["possible_preserved"] == ranks[group]["possible_preserved_strict_order_range"], "ranking")
        checks[group].update(lead_id=leader, earlier_net=pre[leader], later_net=post[leader],
                             preserved_orders=stays, comparable_pairs=len(testable))
    observed = revision["archival_negative_control"]["all"]
    latest = datetime.fromtimestamp(max(timestamps), timezone.utc).isoformat()
    check(len(timestamps) == observed["decisions"] == peers["revision"]["archived"] and
          len(set(timestamps)) == observed["distinct_seconds"] == peers["revision"]["distinct_seconds"] and
          latest == observed["latest_utc"] and max(timestamps) < stamp("2026-12-28"), "freshness")
    checks["dates"] = observed
    return checks


def stress_grid():
    # Extend the initial valid synthetic interval past the point where the passive hold wins.
    gate = run_path(str(HERE / "rev2" / "gate.py"))
    records = read("rev2/Checks.json")
    check(records == run_path(str(HERE / "rev2" / "check.py"))["tests"](), "gate check changed")
    count, rejected = 0, 0
    for i in range(140, 601):
        plan, result, pin, review = gate["example"]()
        comparisons = []
        for case, (cost, fee) in {"standard": (20, 3100), "stress": (50, 6200)}.items():
            hold = int(620_000*Fraction(i, 100)*Fraction(10_000-cost, 10_000)**2)-620_000-2*fee
            result[1][case]["passive"] = hold
            comparisons.append(hold >= result[1][case]["net"])
        review["results_hash"] = gate["digest"](result)
        verdict = gate["assess"](plan, result, pin, review)
        check(verdict["state"] == ("HOLD" if any(comparisons) else "REVIEW_ONLY") and
              verdict["live_authority"] is False, "passive benchmark")
        rejected += any(comparisons)
        count += 1
    check(0 < rejected < count, "unexercised decision branch")
    return dict(invalid_synthetic_cases_held=records["held_count"], additional_ratio_grid=count,
                held_for_control=rejected, review_only=count-rejected, live_permissions=0)


if __name__ == "__main__":
    report = dict(scope="Process check on historical records and invented fixtures only.",
                  calendar=verify_calendar(), peer_checks=verify_peers(), synthetic=stress_grid(),
                  checked_reports=PINNED, verifier_sha256=sha256(Path(__file__).read_bytes()).hexdigest())
    study["emit"]("Checks.json", report)
