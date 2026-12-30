"""Require an exact reviewer statement about one already decoded snapshot.

The caller hashes the original bytes, pins the reviewer and computes selection.
This comparison neither chooses a replacement row nor confers market credit.
"""
import re


_SELECTION = {"matching", "rejected", "first", "accepted_index", "expired"}
_IDENTITY = ("asset", "pool", "cycle", "at_ms")
_SHA256 = re.compile("[0-9a-f]{64}")


def _whole(value):
    return type(value) is int and value >= 0


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _same(left, right):
    # In Python True == 1, including inside ordinary list comparisons.
    if type(left) is not type(right):
        return False
    if type(right) is list:
        return len(left) == len(right) and all(_same(x, y) for x, y in zip(left, right))
    return left == right


def validate(snapshot, raw_digest, review, selection, review_ms):
    """Return None on strict agreement, otherwise raise ValueError."""
    _require(type(snapshot) is dict and type(snapshot.get("kind")) is str
             and snapshot["kind"] in ("synthetic", "retained")
             and type(snapshot.get("rows")) is list, "Invalid snapshot")
    _require(type(raw_digest) is str and _SHA256.fullmatch(raw_digest),
             "Invalid snapshot digest")
    _require(_whole(snapshot.get("captured_ms")) and _whole(review_ms)
             and review_ms >= snapshot["captured_ms"], "Invalid review clock")
    _require(type(selection) is dict and selection.keys() == _SELECTION,
             "Invalid selection fields")
    rows = snapshot["rows"]
    hits = selection["matching"]
    _require(type(hits) is list and all(_whole(i) and i < len(rows) for i in hits)
             and all(a < b for a, b in zip(hits, hits[1:])), "Invalid matching rows")
    _require(_same(selection["rejected"], len(rows) - len(hits)),
             "Inconsistent rejection count")
    first = hits[0] if hits else None
    expired = selection["expired"]
    _require(_same(selection["first"], first), "Wrong first matching row")
    _require(type(expired) is bool and (not expired or first is not None),
             "Inconsistent expiry")
    accepted = None if expired else first
    _require(_same(selection["accepted_index"], accepted), "Wrong accepted row")

    expected = dict(selection, kind=snapshot["kind"], snapshot_sha256=raw_digest,
                    reviewed_ms=review_ms, count=len(rows))
    expected.update(dict.fromkeys(_IDENTITY))
    if accepted is not None:
        row = rows[accepted]
        _require(type(row) is dict and all(_whole(row.get(k)) for k in _IDENTITY),
                 "Missing or invalid accepted identity")
        _require("i" not in row or _same(row["i"], accepted), "Wrong source row index")
        _require(row["at_ms"] <= snapshot["captured_ms"], "Observation follows capture")
        expected.update({k: row[k] for k in _IDENTITY})
    _require(type(review) is dict and review.keys() == expected.keys(),
             "Missing or unexpected review fields")
    for key, value in expected.items():
        _require(_same(review[key], value), "Reviewer disagreement on " + key)
