"""Exact slot support using only the fixed schedule, before the funding check."""
from collections import defaultdict


def supports(rows, selected, design):
    """Return viable zero-based opportunity indices per chronological purchase."""
    if design not in ("count", "ordered"):
        raise ValueError("unknown schedule design")
    decisions = [r["decision"] for r in rows]
    exits = [r["exit"] for r in rows]
    groups = defaultdict(list)
    index = {}
    for i, row in enumerate(rows):
        t = decisions[i]
        if (i and t <= decisions[i-1]) or exits[i] <= t or row.get("status", "ok") != "ok":
            raise ValueError("invalid or unsorted eligible opportunities")
        index[t] = i
        groups[t[:7], row["symbol"]].append(i)

    observed = []
    for sale in selected:
        i = index.get(sale["decision"])
        if i is None or any(sale.get(k) != rows[i].get(k) for k in
                            ("symbol", "entry", "exit", "feed", "micro", "units")):
            raise ValueError("observed purchase absent from eligible opportunities")
        if observed and decisions[i] <= exits[observed[-1]]:
            raise ValueError("incompatible observed schedule")
        observed.append(i)

    all_indices = range(len(rows))
    candidates = [all_indices if design == "count" else groups[decisions[i][:7], rows[i]["symbol"]]
                  for i in observed]
    # The prefix with the earliest exit leaves all possible next decisions open.
    before = []
    earliest = None
    for pool in candidates:
        before.append(earliest)
        earliest = min(exits[i] for i in pool if earliest is None or decisions[i] > earliest)

    # Similarly the suffix with the latest first decision leaves room for all
    # compatible preceding exits. Attaching both witnesses proves feasibility.
    viable = [None] * len(observed)
    latest = None
    for slot in reversed(range(len(observed))):
        feasible_suffix = [i for i in candidates[slot] if latest is None or exits[i] < latest]
        viable[slot] = [i for i in feasible_suffix
                        if before[slot] is None or decisions[i] > before[slot]]
        if observed[slot] not in viable[slot]:
            raise ValueError("observed slot outside complete support")
        latest = max(decisions[i] for i in feasible_suffix)
    return viable


def analyze(rows, selected, design):
    choices = supports(rows, selected, design)
    sizes = [len(indices) for indices in choices]
    forced_slots = [j for j, n in enumerate(sizes, 1) if n == 1]
    return dict(forced=len(forced_slots), viable=len({i for slot in choices for i in slot}),
                min_options=min(sizes, default=0), max_options=max(sizes, default=0),
                per_slot=sizes, forced_slots=forced_slots)
