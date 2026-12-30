"""Independent PIP-622 chronology and market review of one anonymous snapshot.

This reader has no transport, file lookup, enrollment, source of time, or authority.
The caller separately verifies the original ordered source, labels, full ballots,
profile, pricing and clocks. A successful parse alone cannot establish custody.
"""
from datetime import UTC, datetime
from hashlib import sha256
import json
import unicodedata


_MAX = 2**53 - 1
_EARLIEST = int(datetime(2026, 12, 29, 22, 50, 27, tzinfo=UTC).timestamp()) * 1000
_GUARDS = frozenset(("complete", "reference_only", "no_rotation", "disarmed_before", "disarmed_after"))
_HEADER = _GUARDS.union(("kind", "start_ms", "end_ms", "captured_ms", "unreadable", "rows"))
_PROOF = frozenset(("confirmed", "source", "covered", "same_mint", "same_pool"))
_ROW = _PROOF.union(("asset", "pool", "cycle", "i", "at_ms", "market_ms",
                    "migration_ms", "votes", "veto", "dex"))
_ROLES = frozenset(("RUG_GUARD", "MACRO_CHIEF", "MIGRATION"))


def _check(condition, reason):
    if not condition:
        raise ValueError(reason)


def _unique(items):
    obj = dict(items)
    _check(len(obj) == len(items), "duplicate key")
    return obj


def _integer(text):
    _check(len(text) <= 17, "oversize integer")
    val = int(text)
    _check(abs(val) <= _MAX, "unsafe integer")
    return val


def _noninteger(_):
    raise ValueError("noninteger number")


def _decode(raw):
    _check(type(raw) is bytes and 0 < len(raw) <= 1048576, "expected 1 to 1048576 bytes")
    try:
        obj = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique,
                         parse_int=_integer, parse_float=_noninteger, parse_constant=_noninteger)
    except (UnicodeError, RecursionError, json.JSONDecodeError):
        raise ValueError("invalid UTF-8 JSON") from None
    _check(type(obj) is dict and obj.keys() == _HEADER, "invalid snapshot fields")
    stack = [(obj, 0)]
    while stack:
        value, depth = stack.pop()
        if type(value) is str:
            _check(all(unicodedata.category(ch) not in ("Cc", "Cf", "Cs") for ch in value),
                   "unsafe string")
        elif type(value) in (list, dict):
            _check(depth < 64, "excess nesting")
            if type(value) is dict:
                stack.extend((key, depth + 1) for key in value)
                value = value.values()
            stack.extend((item, depth + 1) for item in value)
    return obj


def _positive(number):
    return type(number) is int and 1 <= number <= _MAX


def _ballot(row):
    votes = row["votes"]
    _check(type(votes) is list and len(votes) == 3 and type(row["veto"]) is bool,
           "invalid ballot or veto")
    remaining = set(_ROLES)
    affirmative = not row["veto"]
    for v in votes:
        _check(type(v) is dict and v.keys() == {"agent", "vote"}, "invalid vote fields")
        _check(type(v["agent"]) is str and v["agent"] in remaining, "unknown or repeated voter")
        remaining.remove(v["agent"])
        _check(v["vote"] in ("YES", "NO", "ABSTAIN"), "invalid vote")
        if v["vote"] != "YES":
            affirmative = False
    return affirmative


def _review(doc, digest, now):
    """Reconstruct the ordered selection independently, after validating the scope."""
    start, end, seal = (doc[k] for k in ("start_ms", "end_ms", "captured_ms"))
    _check(all(_positive(t) for t in (start, end, seal, now)) and start < end <= seal <= now,
           "invalid window, capture or review clock")
    _check(all(doc[k] is True for k in _GUARDS) and type(doc["unreadable"]) is int
           and doc["unreadable"] == 0, "incomplete or unguarded source")
    rows = doc["rows"]
    _check(type(rows) is list and rows, "no observation")
    previous = start
    labels = set()
    matches = []
    deadline = None
    for i, row in enumerate(rows):
        _check(type(row) is dict and row.keys() == _ROW, "invalid row fields")
        _check(type(row["i"]) is int and row["i"] == i, "original position lost")
        at = row["at_ms"]
        _check(_positive(at) and previous <= at < end
               and at - previous <= (90000 if i == 0 else 120000), "invalid scan chronology")
        previous = at
        _check(_positive(row["cycle"]), "invalid cycle")
        for key in ("asset", "pool"):
            label = row[key]
            _check(_positive(label) and label not in labels, "repeated or ambiguous identity")
            labels.add(label)
        dex = row["dex"]
        _check(type(dex) is str and dex and dex.strip() == dex, "invalid venue")
        _check(all(type(row[k]) is bool for k in _PROOF), "invalid evidence flag")
        times = (row["market_ms"], row["migration_ms"])
        _check(all(t is None or _positive(t) for t in times), "invalid source timestamp")
        agreed = _ballot(row)
        if (agreed and dex == "pumpswap" and all(row[k] for k in _PROOF)
                and all(t is not None and 0 <= at - t <= 90000 for t in times)):
            if not matches:
                deadline = min(times) + 90000
            matches.append(i)
    _check(end - previous <= 90000, "missing end of window")
    first = matches[0] if matches else None
    expired = deadline is not None and now > deadline
    accepted = None if expired else first
    identity = rows[accepted] if accepted is not None else {}
    return dict(kind=doc["kind"], snapshot_sha256=digest, reviewed_ms=now, count=len(rows),
                matching=matches, rejected=len(rows) - len(matches), first=first,
                expired=expired, accepted_index=accepted, asset=identity.get("asset"),
                pool=identity.get("pool"), cycle=identity.get("cycle"), at_ms=identity.get("at_ms"))


def verify(snapshot_bytes: bytes, reviewed_ms: int, *, synthetic: bool) -> dict:
    """Return the exact round 29 Review object, or raise ValueError for invalid evidence.

    A missing or stale source, negative vote or veto disqualifies that row at scan.
    Expiry at review never promotes another row. The single shortlist must contain
    1–3 positions from one cycle in a 30000 ms half-open interval. Empty, incomplete
    or malformed windows must be recorded separately by the caller.
    """
    _check(type(synthetic) is bool, "explicit Boolean kind required")
    doc = _decode(snapshot_bytes)
    _check(doc["kind"] == ("synthetic" if synthetic else "retained"), "wrong evidence kind")
    _check(_positive(doc["start_ms"]) and _positive(doc["end_ms"])
           and doc["end_ms"] - doc["start_ms"] == 30000, "expected 30-second window")
    if not synthetic:
        _check(doc["start_ms"] >= _EARLIEST, "historical window")
    rows = doc["rows"]
    _check(type(rows) is list and 1 <= len(rows) <= 3, "expected one nonempty shortlist")
    _check(all(type(r) is dict and r.get("cycle") == rows[0].get("cycle") for r in rows),
           "expected a single scan cycle")
    return _review(doc, sha256(snapshot_bytes).hexdigest(), reviewed_ms)
