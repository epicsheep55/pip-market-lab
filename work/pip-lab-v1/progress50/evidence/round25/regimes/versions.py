"""Check paper-run boundaries against an independently pinned archive.

Digests establish internal consistency. The caller must pin the supplied
history separately, since a rewritten history could also supply new digests.
"""
from datetime import datetime
import re

from common import digest

_TERMS = {"venue", "size", "entry", "exit", "stop", "costs"}
_FIELDS = _TERMS | {"frozen", "start", "hold_seconds", "hash"}
_EVENTS = {"signal", "entry", "stop_at", "exit"}
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")


def _instant(value):
    if type(value) is not str or not _UTC.fullmatch(value):
        raise ValueError("Expected a whole-second UTC timestamp")
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        raise ValueError("Invalid UTC date or time") from None


def _check_run(rule, rows, previous_end, seen):
    if type(rule) is not dict or rule.keys() != _FIELDS:
        raise ValueError("Incomplete or unexpected rule fields")
    if any(type(rule[k]) is not str or not rule[k].strip() for k in _TERMS):
        raise ValueError("Rule terms must be nonempty strings")
    if type(rule["hold_seconds"]) is not int or rule["hold_seconds"] <= 0:
        raise ValueError("Invalid holding interval")
    start = _instant(rule["start"])
    if _instant(rule["frozen"]) >= start:
        raise ValueError("Rule must be frozen before the test starts")
    fingerprint = digest({k: rule[k] for k in rule if k != "hash"})
    if rule["hash"] != fingerprint:
        raise ValueError("Rule content differs from its digest")
    if fingerprint in seen:
        raise ValueError("Rule digest already archived")
    if previous_end is not None and start <= previous_end:
        raise ValueError("New test must start after all earlier observations")
    seen.add(fingerprint)
    if type(rows) is not list:
        raise ValueError("Expected a list of observations")
    for row in rows:
        if type(row) is not dict or row.get("rule") != fingerprint:
            raise ValueError("Observation belongs to a different rule")
    return start


def validate(rule, rows, history):
    """Validate rule bindings and consecutive test windows without editing inputs."""
    if type(history) is not list:
        raise ValueError("Expected a list of archived runs")
    previous_end = None
    seen = set()
    for archive in history:
        if type(archive) is not dict or archive.keys() != {"rule", "rows", "digest"}:
            raise ValueError("Invalid archived run")
        old_rule, old_rows = archive["rule"], archive["rows"]
        previous_end = _check_run(old_rule, old_rows, previous_end, seen)
        try:
            expected = digest({"rule": old_rule, "rows": old_rows})
        except (TypeError, ValueError, OverflowError, RecursionError):
            raise ValueError("Cannot verify archived content") from None
        if archive["digest"] != expected:
            raise ValueError("Archived content differs from its digest")
        # Even an empty archive reserves its start. A missed signal or an
        # open debit can extend the window without a completed sale.
        for row in old_rows:
            if not _EVENTS.issubset(row) or row["signal"] is None:
                raise ValueError("Incomplete archived event fields")
            for field in _EVENTS:
                if row[field] is not None:
                    previous_end = max(previous_end, _instant(row[field]))
    _check_run(rule, rows, previous_end, seen)
