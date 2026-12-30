"""Independent fixture reader and narrow consistency oracle, no application imports."""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent
PIN = "4cdbd3d0342b32c0d2588de654dea9f809255825d5fc6e71b147bbec346a1c7b"


def _decode(row):
    if set(row) == {"float"}:
        return {"nan": math.nan, "inf": math.inf, "-inf": -math.inf}[row["float"]]
    return row


def _strict(value):
    raise ValueError("nonstandard number " + value)


def load_cases():
    path = HERE / "Cases.json"
    if not 0 < path.stat().st_size < 100_000:
        raise ValueError("unexpected fixture size")
    source = path.read_bytes()
    if sha256(source).hexdigest() != PIN:
        raise ValueError("fixtures changed")
    data = json.loads(source, parse_constant=_strict, object_hook=_decode)
    return data["now"], data["cases"]


def _clock(x):
    return type(x) in (int, float) and 0 < x < 10**11 and math.isfinite(x)


def _index(x):
    return type(x) is int and 0 <= x < 2**63


def expected(status, now):
    """Only the closed English reasons in these fixtures have known dispositions."""
    if "quote_monitor" not in status:
        return None, None
    m = status["quote_monitor"]
    scans = status.get("scans")
    if type(m) is not dict or type(scans) is not list:
        return False, False
    for obj in (status, m):
        if not _clock(obj.get("at")) or not _index(obj.get("cycle")):
            return False, False
    if status["at"] != m["at"] or status["cycle"] != m["cycle"]:
        return False, False
    fields = ("skipped", "requested", "failed", "complete")
    if not all(_index(m.get(key)) for key in fields):
        return False, False
    if m["requested"] + m["skipped"] != len(scans) or m["requested"] != m["failed"] + m["complete"]:
        return False, False
    deadline = m.get("fresh_until")
    if type(deadline) not in (float, int):
        return False, False
    if m["complete"] == 0 and deadline != 0:
        return False, False
    if not scans:
        return None, False

    skipped = failures = 0
    covered = []
    for row in scans:
        if not isinstance(row, dict) or row.get("source") != "live":
            return False, False
        if not _index(row.get("cycle")) or row["cycle"] != m["cycle"]:
            return False, False
        if not _clock(row.get("at")) or row["at"] > m["at"]:
            return False, False
        label = row.get("quote_status")
        if label == "No detail available":
            return None, None
        if row.get("quote_coverage") is not (label == "Two-way quote checked"):
            return False, False
        if row["quote_coverage"]:
            covered.append(row["at"])
        elif label in {"Quote skipped after a failed safety check",
                       "Quote deferred · required Sniper chart check failed"}:
            skipped += 1
        elif label in {"invalid screening amount", "exit quote timed out",
                       "Impact above limit on entry · exit quote skipped"}:
            failures += 1
        else:
            raise ValueError("unexpected fixture label")
    if (skipped, failures, len(covered)) != (m["skipped"], m["failed"], m["complete"]):
        return False, False
    if not covered:
        return True, False
    # Each completed pair was current at its own review. Its deadline therefore
    # lies within [review, review + 60]. The maximum of those deadlines must lie
    # within the corresponding interval for the latest *covered* review.
    if not _clock(deadline) or not max(covered) <= deadline <= max(covered) + 60:
        return False, False
    return True, now <= deadline


def verify():
    now, cases = load_cases()
    if len(cases) != len({row["name"] for row in cases}):
        raise ValueError("duplicate case name")
    totals = Counter()
    for row in cases:
        actual = expected(row["status"], now)
        if actual[0] is not row["valid"] or actual[1] is not row["recent"]:
            raise ValueError((row["name"], actual, row["valid"], row["recent"]))
        totals[actual] += 1
    if totals != {(False, False): 103, (True, True): 7, (True, False): 5,
                  (None, False): 1, (None, None): 2}:
        raise ValueError("unexpected fixture totals")
    return {"fixtures": len(cases), "malformed": 103, "recent": 7,
            "valid_without_recent": 5, "partly_unspecified": 3}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
