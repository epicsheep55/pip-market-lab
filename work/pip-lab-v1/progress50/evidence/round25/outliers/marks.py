"""Cumulative checkpoints for one normalized, chronological paper record."""
from common import digest


MARKS = (10, 25, 50, 100)


def report(rows, reviews):
    """Bind a check to every observation through the marked sale, in order.

    The surrounding audit verifies the rule, evidence, timing and reviewer.
    A checkpoint requires one unambiguous receipt for its exact prefix.
    """
    approvals = {}
    for receipt in reviews:
        mark = receipt.get("mark") if isinstance(receipt, dict) else None
        if type(mark) is not int or mark not in MARKS:
            continue
        # A duplicate blocks this mark regardless of submission order or contents.
        if mark in approvals or receipt.get("checked") is not True:
            approvals[mark] = None
        else:
            proof = receipt.get("digest")
            approvals[mark] = proof if type(proof) is str else None
    seen, prefixes = set(), {}
    closed = 0
    for end, row in enumerate(rows, 1):
        if row["id"] in seen:
            raise ValueError("duplicate observation")
        seen.add(row["id"])
        if row["status"] == "closed":
            closed += 1
            if closed in MARKS:
                # Signal order places misses during a hold after its funded row.
                # Canonical UTC strings sort in time order. Timestamp-free unit
                # fixtures retain the closed-row boundary.
                exit_at = row.get("exit")
                while exit_at and end < len(rows):
                    following = rows[end]
                    signal = following.get("signal")
                    if following["status"] != "missed" or not signal or signal > exit_at:
                        break
                    end += 1
                prefixes[closed] = digest(rows[:end])
        elif row["status"] not in ("missed", "open"):
            raise ValueError("unknown observation status")
    return [
        dict(mark=m, reached=m in prefixes, reviewed=m in prefixes and approvals.get(m) == prefixes[m],
             digest=prefixes.get(m))
        for m in MARKS
    ]
