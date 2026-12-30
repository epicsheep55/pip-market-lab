"""Pair dates for coverage only. No return, clearance or execution logic."""
from collections import Counter
import re

BASE, NEXT = "2026-12-30", "2026-12-31"
FIELDS = frozenset(("source","country","venue","symbol","name","kind","currency","price",
                    "price_kind","asof","prior","prior_asof"))


def _index(rows, expected):
    if type(rows) is not list or not rows:
        raise ValueError("missing_rows")
    by_code = {}
    for row in rows:
        if type(row) is not dict or not FIELDS <= row.keys():
            raise ValueError("invalid_structure")
        if (row["source"],row["country"],row["venue"]) != ("twse","TW","XTAI"):
            raise ValueError("market_mismatch")
        if row["asof"] != expected:
            raise ValueError("session_mismatch")
        key = row["symbol"]
        if type(key) is not str or not re.fullmatch(r"[A-Z0-9]{4,6}",key):
            raise ValueError("invalid_symbol")
        if key in by_code:
            raise ValueError("duplicate_symbol")
        by_code[key] = row
    return by_code


def _classify(code, a, b):
    if a is None:
        return "absent_first"
    if b is None:
        return "absent_second"
    if a["kind"] != b["kind"]:
        return "class_changed"
    if (a["kind"] != "common" or code.startswith(("91","92"))
            or not re.fullmatch(r"[1-9][0-9]{3}",code)):
        return "outside_common"
    name = a["name"]
    if (type(name) is not str or not name or name.strip() != name or not name.isprintable()
            or name != b["name"]):
        return "name_unverified"
    if a["currency"] != "TWD" or b["currency"] != "TWD":
        return "unit_unconfirmed"
    for row in (a,b):
        if row["prior"] is not None or row["prior_asof"] is not None:
            return "unexpected_prior"
        price = row["price"]
        if row["price_kind"] != "close" or price is None:
            return "missing_close"
        if (type(price) is not str or not re.fullmatch(r"(?:0|[1-9][0-9]{0,12})(?:\.[0-9]{1,8})?",price)
                or not any("1"<=c<="9" for c in price)):
            return "invalid_close"
    return None


def pair(first,second):
    result = dict(status="withheld", dates=[BASE,NEXT], candidates=[], reasons={},
                  verified_pairs=0, returns=[], orders=0, research_only=True,
                  action_clearance="absent", permanent_identity="unconfirmed",
                  investment_eligible=False)
    try:
        one, two = _index(first,BASE), _index(second,NEXT)
    except ValueError as exc:
        result["reasons"] = {str(exc):1}
        return result
    reasons = Counter()
    for code in sorted(one.keys() | two.keys()):
        reason = _classify(code,one.get(code),two.get(code))
        if reason:
            reasons[reason] += 1
        else:
            result["candidates"].append(code)
    result["reasons"] = dict(sorted(reasons.items()))
    if result["candidates"]:
        result["status"] = "matched"
    return result
