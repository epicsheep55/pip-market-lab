"""PIP-441. Offline, retrospective matching of immutable research reads only.

The only output is one producer index per retained review. No task is ever
submitted and an invalid group falls back to the original independent slots.
"""
from collections import defaultdict
from datetime import datetime, timedelta
from itertools import groupby
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
identity = run_path(str(HERE / "identity/key.py"))
valid = run_path(str(HERE / "freshness/guard.py"))["valid"]
FIELDS = {*identity["FIELDS"], "review", "observed_at", "expires_at", "result", "status"}
RECEIPT = ("observed_at", "expires_at", "result")


def eligible(row):
    # Only the versioned, read-only fixture contract is eligible. Unknown
    # fields may hide a different route, policy, side, cost or deadline.
    if row.keys() != FIELDS or identity["key"](row) is None or not valid(row):
        return False
    if row["operation"] != "read" or row["freshness"] != "60s" or row["parameters"] != "v1":
        return False
    observed = datetime.fromisoformat(row["observed_at"])
    expires = datetime.fromisoformat(row["expires_at"])
    return expires - observed <= timedelta(seconds=60)


def schedule(jobs):
    """Map archived rows to a prior row or themselves, with no cross-batch state."""
    if type(jobs) is not list or len(jobs) > 4096:
        raise ValueError("Expected one bounded list of up to 4,096 reviews")
    seen = set()
    for row in jobs:
        if type(row) is not dict:
            raise ValueError("Malformed review")
        consumer = row.get("review")
        if type(consumer) is not str or not consumer.strip() or consumer in seen:
            raise ValueError("Missing or repeated consumer ID")
        seen.add(consumer)
    producers = list(range(len(jobs)))

    def boundary(i):
        row = jobs[i]
        return row.get("cycle"), row.get("requested_at")

    for _, indices in groupby(range(len(jobs)), key=boundary):
        groups = defaultdict(list)
        for index in indices:
            key = identity["request_key"](jobs[index])
            if key is not None:
                groups[key].append(index)
        for members in groups.values():
            if len(members) < 2 or not all(eligible(jobs[i]) for i in members):
                continue
            first = members[0]
            # Treat any disagreement as a veto, never as a reason to pick
            # the successful result, a later observation or the majority.
            if all(jobs[i][f] == jobs[first][f] for i in members[1:] for f in RECEIPT):
                for i in members[1:]:
                    producers[i] = first
    return producers
