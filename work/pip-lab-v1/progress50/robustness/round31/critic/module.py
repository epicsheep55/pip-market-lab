"""Independent forward schedule counts and zero-based rank verification."""
from bisect import bisect_left
from datetime import datetime, timedelta
from itertools import accumulate


def require(condition, message):
    if not condition:
        raise ValueError(message)


def hour(text):
    value = datetime.fromisoformat(text)
    require(value.utcoffset() == timedelta(0) and not (value.minute or value.second or value.microsecond),
            "Invalid UTC hour")
    return value


def analyze(rows, selected, design, examples):
    """Check compatible schedules before funding. Neither prices nor returns enter the count."""
    require(design in ("count", "ordered"), "Unknown design")
    n, m = len(rows), len(selected)
    starts, ends, labels = [], [], []
    by_decision = {}
    for i, row in enumerate(rows):
        require(row.get("status", "ok") == "ok" and bool(row["symbol"]), "Ineligible appointment")
        start, finish = hour(row["decision"]), hour(row["exit"])
        require(not starts or starts[-1] < start, "Repeated or unsorted decision")
        require(start < finish, "Nonpositive decision-to-sale time")
        if "entry" in row:
            require(start < hour(row["entry"]) <= finish, "Invalid entry")
        require(all(row.get(k) == rows[0].get(k) for k in ("feed", "micro")), "Mixed ledgers")
        by_decision[start] = i
        starts.append(start)
        ends.append(finish)
        labels.append((start.year, start.month, row["symbol"]))

    observed = []
    for row in selected:
        start = hour(row["decision"])
        require(start in by_decision, "Observed decision missing")
        i = by_decision[start]
        require(row["symbol"] == rows[i]["symbol"] and hour(row["exit"]) == ends[i],
                "Observed selection does not match the appointment")
        for field in ("entry", "feed", "micro"):
            if field in rows[i]:
                require(row.get(field) == rows[i][field], "Observed ledger mismatch")
        observed.append(i)
    slots = [labels[i] for i in observed]

    def compatible(indices):
        require(len(indices) == m, "Wrong number of positions")
        for slot, i in enumerate(indices):
            require(type(i) is int and 0 <= i < n, "Invalid index")
            require(slot == 0 or ends[indices[slot-1]] < starts[i], "Positions overlap or share sale hour")
            require(design == "count" or labels[i] == slots[slot], "Wrong ordered month or symbol")

    compatible(observed)
    # Stop exits can reverse the order of sales. For each decision find the
    # prefix of prior sale endpoints strictly earlier than that decision.
    by_end = sorted(range(n), key=ends.__getitem__)
    end_times = [ends[i] for i in by_end]
    limit = [bisect_left(end_times, time) for time in starts]
    allowed = {label: [i for i in range(n) if labels[i] == label] for label in set(slots)}

    def count_endings(target=None):
        if m == 0:
            return 1 if target is None else 0
        prior = [0] * n
        for slot, label in enumerate(slots):
            sums = list(accumulate((prior[j] for j in by_end), initial=0))
            current = [0] * n
            for i in (range(n) if design == "count" else allowed[label]):
                # Count paths ending exactly at i. A path precedes target if
                # its prefix already preceded it, or its first difference is
                # a larger index here. At fixed length, skipping comes first.
                paths = sums[limit[i]]
                if target is None:
                    paths += int(slot == 0)
                elif i > target[slot] and (slot == 0 or ends[target[slot-1]] < starts[i]):
                    paths += 1
                current[i] = paths
            prior = current
        return sum(prior)

    total = count_endings()
    require(total > 0, "Actual selection missing from support")
    for rank, indices in examples:
        require(type(rank) is int and 0 <= rank < total, "Rank outside support")
        compatible(indices)
        recovered = count_endings(indices)
        require(rank == recovered, f"Rank {rank} disagrees with independent rank {recovered}")
    return {"total": total}
