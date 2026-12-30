"""Exact news association against an operator-supplied inventory. No I/O.

The event must have been approved by the source and chronology checks.
This layer validates its listing references, never issuer prose or timeliness.
"""
import re


_FIELDS = ("country", "venue", "symbol", "instrument_id")
_CATEGORIES = ("earnings", "guidance", "contract", "deal", "capital", "dividend",
               "people", "legal", "filing", "regulatory", "halt", "macro", "operations", "risk")
_US_VENUES = ("XNAS", "NYSE", "CBOE", "TXSE")
_WARNED_IDS = frozenset(("BBG00Z2WSFL2", "BBG000BB9KX2"))
_WARNED_SLOTS = frozenset((("IL", "XTAE", "RADA"), ("CA", "XTSE", "AXU")))
_KINDS = ("common", "reit", "adr", "preferred", "fund", "other", "unknown")


def _require(condition):
    if not condition:
        raise ValueError("Invalid or ambiguous listing reference")


def _figi(value):
    if type(value) is not str or not re.fullmatch(r"BBG[0-9BCDFGHJKLMNPQRSTVWXYZ]{8}[0-9]", value):
        return False
    total = sum(sum(divmod(int(c, 36) * (1 + i % 2), 10)) for i, c in enumerate(value[:-1]))
    return (total + int(value[-1])) % 10 == 0


def _requested(event):
    _require(type(event) is dict and event.get("category") in _CATEGORIES)
    requests = event.get("listings")
    _require(type(requests) is list)
    if not requests:
        _require(event["category"] == "macro")
        return {}
    _require(event["category"] != "macro")
    wanted = {}
    for ref in requests:
        _require(type(ref) is dict and ref.keys() == set(_FIELDS))
        _require(all(type(x) is str for x in ref.values()))
        country, venue, symbol, value = (ref[k] for k in _FIELDS)
        slot = country, venue, symbol
        _require(slot not in wanted and slot not in _WARNED_SLOTS and value not in _WARNED_IDS)
        _require(re.fullmatch(r"[A-Z0-9]+(?:-[A-Z0-9]+)*", symbol) and len(symbol) <= 64)
        if country == "US":
            _require(venue in _US_VENUES and re.fullmatch(r"sec:cik:[0-9]{10}", value)
                     and value != "sec:cik:0000000000")
        else:
            _require((country, venue) == ("IL", "XTAE") and _figi(value))
        wanted[slot] = value
    return wanted


def _check(row, value):
    _require(row.get("kind") in _KINDS)
    _require(row.get("active", True) is True)
    for field in ("historical", "inactive", "stale", "freshness_conflict", "identity_conflict",
                  "duplicate", "delisted", "suspended"):
        _require(row.get(field, False) is False)
    _require(row.get("warning") in (None, "") and row.get("warnings") in (None, []))
    if row["country"] == "US":
        _require(row.get("issuer_id") == value and row.get("source") == "us_directory")
        _require(row.get("provider") == ("nasdaq" if row["venue"] == "XNAS" else "sec"))
        _require(row.get("timing") in ("No verified market price", "Older SEC reference · estimated session"))
        _require(row.get("figi") is None)
    else:
        _require(row.get("figi") == value and row.get("issuer_id") is None)
        _require(row.get("source") == "openfigi_xtae" and row.get("exch_code") == "IT")
        _require(row.get("timing") == "Directory only · trading status unknown")
        ids = (value, row.get("composite_figi"), row.get("shareclass_figi"))
        _require(all(_figi(x) and x not in _WARNED_IDS for x in ids) and len(set(ids)) == 3)


def _match(event, rows):
    wanted = _requested(event)
    _require(type(rows) is list)
    if not wanted:
        return []
    found = {}
    venue_ids = {value for slot, value in wanted.items() if slot[0] == "IL"}
    _require(len(venue_ids) == sum(slot[0] == "IL" for slot in wanted))
    for row in rows:
        _require(type(row) is dict)
        slot = (row.get("country"), row.get("venue"), row.get("symbol"))
        _require(all(type(part) is str and part for part in slot))
        if venue_ids:
            for role in ("figi", "composite_figi", "shareclass_figi"):
                value = row.get(role)
                _require(value is None or type(value) is str)
                if value in venue_ids:
                    _require(role == "figi" and wanted.get(slot) == value)
        if slot in wanted:
            _require(slot not in found)
            _check(row, wanted[slot])
            found[slot] = row
    _require(found.keys() == wanted.keys())
    return [(slot + (wanted[slot],), found[slot]) for slot in sorted(wanted)]


def resolve(event, rows):
    """Return sorted (country, venue, symbol, instrument_id) tuples or raise ValueError."""
    return [key for key, _ in _match(event, rows)]


def describe(event, rows):
    """Optional companion preserving the snapshot type and its uncertainties."""
    return [dict(zip(_FIELDS, key)) | dict(kind=row["kind"],
            kind_uncertain=row["kind"] == "unknown", timing=row["timing"], active_verified=False)
            for key, row in _match(event, rows)]
