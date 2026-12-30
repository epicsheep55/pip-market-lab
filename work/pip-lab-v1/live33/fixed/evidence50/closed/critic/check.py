"""Independent count of one closed comparison. Never open another input."""
from collections import Counter
from hashlib import sha256
import json


OBSERVATIONS = "fcf6386d1c9855cda1f732c2bddd09c509cc4ff65e0e98b8c87d364438cd4cb3"
NORMALIZED = "2e2ace4865e950b7b429657120a7f400542bf101f3d1d15ce20e73c37ce3623b"
SCHEDULE = "ABBA" "BAAB" "ABBA"
START = 1798641346461819


def require(ok, code):
    if not ok:
        raise ValueError(code)


def proof(envelope):
    """A closed disjoint-cohort check. Only refusal headers exist in this release."""
    material = json.dumps(envelope, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    require(sha256(material).hexdigest() == NORMALIZED, "not the pinned closed observation")
    require(envelope["start_us"] == START and envelope["until_us"] == START+1_800_000_000, "window")
    seen, holds, assigned = {}, [], []
    repeats = moved = 0
    starts, spans = [], []
    previous = START-1
    # Reserve all first appearances before inspecting any result.
    for pos, (cycle, arm) in enumerate(zip(envelope["cycles"], SCHEDULE, strict=True), 1):
        opening, review = cycle["screen_us"], cycle["review_us"]
        require(cycle["position"] == pos and previous < opening <= review < envelope["until_us"], "order")
        previous = review
        starts.append(opening)
        spans.append(review - opening)
        require(0 < len(cycle["rows"]) <= 3 and spans[-1] < 30_000_000, "screen")
        for j, row in enumerate(cycle["rows"], 1):
            require(row["slot"] == j and row["selected"] is True and row["started"] is False, "slot")
            coin, size = row["coin"], row["amount"]
            if coin in seen:
                repeats += 1
                moved += seen[coin] != size
                require(row["preflight"] is None and row["attempt"] is None, "reassignment")
                continue
            seen[coin] = size
            if row["preflight"] is False:
                require(row["attempt"] is None, "held attempt")
                holds.append([pos, j, size])
            else:
                require(row["preflight"] is True, "unknown preflight")
                assigned.append((pos, j, arm, size, row["attempt"]))
    gaps = [b-a for a, b in zip(starts, starts[1:])]
    # Registered.md specifies approximately 30 seconds. Non-overlap was
    # checked above against previous review. Keep deviations descriptive.
    earlier = [i for i, gap in enumerate(gaps, 2) if gap < 30_000_000]
    bins, failures = Counter(), []
    for pos, slot, arm, size, observation in assigned:
        require(observation is not None, "missing assigned result")
        require((observation["method"], observation["bps"]) ==
                (("order", 74) if arm == "A" else ("build", 75)), "method")
        require(observation["amount"] == size and observation["event"] == "entry_refused", "outcome")
        bins[(1+(pos-1)//4, arm, size)] += 1
        failures.append([pos, slot, arm, size, observation["reason"]])
    table = []
    for block in (1, 2, 3):
        for size in sorted(set(seen.values())):
            a, b = (bins[block, arm, size] for arm in "AB")
            table.append(dict(round=block, amount=size, order_assigned=a, build_assigned=b,
                              order_availability=[0, a] if a else None,
                              build_availability=[0, b] if b else None))
    comparable = sum(bool(row["order_assigned"] and row["build_assigned"]) for row in table)
    require(len(seen) == len(assigned) + len(holds) and sum(bins.values()) == len(failures), "balance")
    return dict(positions=len(starts), slots=len(seen)+repeats, original=len(seen), repeats=repeats,
                repeats_at_another_size=moved, held=holds, assigned=len(assigned),
                outcomes=dict(success=0, failure=len(failures), late=0, missing=0),
                missing_positions=0, empty_positions=0, by_round_and_size=table, refusals=failures,
                timing_us=dict(first_offset=starts[0]-START, last_review_offset=previous-START,
                               below_30s_positions=earlier, overlapping_screens=0,
                               start_gap_range=[min(gaps), max(gaps)], screen_to_review_range=[min(spans), max(spans)]),
                comparable_round_size_cells=comparable,
                decision="No method ranking. No round and amount had both methods assigned.",
                disproof="The two 50-cent refusals occurred in different rounds on distinct markets. Four Order refusals versus one Build refusal reflect different exposure. An empty denominator has no rate.",
                limit="The projection establishes screen and review order only. Refusal records lack leg clocks, so they cannot independently prove request timing or provider behavior. No complete pair establishes a gross ratio, after-cost result or approval.",
                credit_added=0, verified_trades=0, live_authority=False)
