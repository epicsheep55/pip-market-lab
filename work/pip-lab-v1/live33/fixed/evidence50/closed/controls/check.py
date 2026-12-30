"""Independent closed enrollment count. Only the supplied anonymous object is consumed."""
from collections import Counter
from hashlib import sha256
import json


SOURCES = {
    "operator/study/Registered.md": "5bcb148fc0e7284ae4335fabe14f2c92fae6b748d6702473c566b28a19bf1c7d",
    "operator/study/Preflight.json": "826872afd5d7d7b2af500f7d08e845b324de418d244751e3a686150c0528128e",
    "operator/study/one/Research.json": "b3d42a179cbcfc0a405af8da6d061b0c1b8bafde73db5a1c835e2e8682c3314c",
    "operator/study/one/Observations.json": "fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3",
}
SEALED_US = 1798641341461819
METHODS = {"A": ("order", 74), "B": ("build", 75)}


def proof(envelope):
    """Check the registered, complete record only. Do not infer eligibility from an outcome."""
    checks = 0
    def need(ok):
        nonlocal checks
        if not ok:
            raise ValueError("closed enrollment record differs")
        checks += 1

    start, end = envelope["start_us"], envelope["until_us"]
    need(start == SEALED_US + 5_000_000 and end == start + 1_800_000_000)
    cycles = envelope["cycles"]
    need(type(cycles) is list and len(cycles) == 12)
    first, gaps, assigned = {}, [], []
    previous, last_review = None, start
    rounds = [Counter() for _ in range(3)]
    for p, (arm, cycle) in enumerate(zip("ABBABAABABBA", cycles, strict=True), 1):
        screen, review, rows = cycle["screen_us"], cycle["review_us"], cycle["rows"]
        need(cycle["position"] == p and type(screen) is int and type(review) is int)
        need(last_review <= screen <= review < end)
        if previous is not None:
            need(previous < screen)
            gaps.append(screen - previous)
        previous, last_review = screen, review
        need(type(rows) is list and len(rows) == 3)  # Observed count, not a sampling target.
        block = (p - 1) // 4
        count = rounds[block]
        for slot, row in enumerate(rows, 1):
            coin, units = row["coin"], row["amount"]
            need(row["slot"] == slot and row["selected"] is True and row["started"] is False)
            need(all(type(v) is int and v > 0 for v in (coin, row["pool"], units)))
            count["selected"] += 1
            if coin in first:
                original_units, original_passed = first[coin]
                count["repeats"] += 1
                count["changed_size_repeats"] += int(units != original_units)
                count["repeats_after_hold"] += int(not original_passed)
                need(row["preflight"] is None and row["attempt"] is None)
                continue
            passed = row["preflight"]
            need(coin == len(first) + 1 and type(passed) is bool)
            first[coin] = (units, passed)
            count["screened"] += 1
            if not passed:
                count["held"] += 1
                need(row["attempt"] is None)
                continue
            # Lock the denominator before inspecting even the presence of an attempt.
            method, bps = METHODS[arm]
            assigned.append([p, slot, method, units])
            count["assigned"] += 1
            attempt = row["attempt"]
            if attempt is None:
                count["missing_results"] += 1
            else:
                need((attempt["method"], attempt["bps"], attempt["amount"]) == (method, bps, units))
    total = sum(rounds, Counter())
    need(total["selected"] == total["repeats"] + len(first))
    need(len(first) == total["screened"] == total["held"] + len(assigned))
    need(total["assigned"] == len(assigned))
    encoded = (json.dumps(envelope, ensure_ascii=True, sort_keys=True, indent=1, allow_nan=False)
               + "\n").encode("ascii")
    need(sha256(encoded).hexdigest() == SOURCES["operator/study/one/Observations.json"])
    return dict(checks=checks, positions=len(cycles), missing_positions=0, empty_positions=0,
                unknown_slots=0, unknown_first_preflights=0, spacing_us=[min(gaps), max(gaps)],
                selected=total["selected"], repeats=total["repeats"], screened=len(first),
                held=total["held"], unassigned=total["held"] + total["repeats"],
                assigned=len(assigned), missing_results=total["missing_results"],
                changed_size_repeats=total["changed_size_repeats"], repeats_after_hold=total["repeats_after_hold"],
                round_counts=[{k: r[k] for k in ("screened", "held", "repeats", "assigned")} for r in rounds],
                position_slot_method_units=assigned,
                limits="Screened means a first appearance with a recorded preflight decision. "
                       "The projection cannot verify omitted upstream candidates or grant market credit.")
