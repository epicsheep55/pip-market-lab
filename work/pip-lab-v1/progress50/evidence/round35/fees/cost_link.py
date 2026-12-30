"""Match an independently reviewed cost decision to one exact paper pair.

The caller authenticates the retained review. This check cannot certify the
reviewer, calculate a missing expense, grant permission or count a trade.
"""
import re


_SHARED = frozenset(("pair_ref", "principal", "buy_minimum", "sale_minimum", "profile", "at_ms"))
_COST = _SHARED | {"cost_ref", "review_ref", "validated_ms", "expires_ms", "coverage",
                   "cap_met", "recovery_met", "counted_once", "expected_refund_credited"}
_COVERAGE = frozenset(("entry_fees", "network", "setup", "rent", "exit_fees", "net_sale"))
_REFERENCE = re.compile(r"[0-9a-f]{64}")


def linked(pair, cost, review_ms):
    """Return False for any missing, inconsistent, expired or adverse evidence."""
    if type(pair) is not dict or type(cost) is not dict or type(review_ms) is not int:
        return False
    if not _SHARED.issubset(pair) or cost.keys() != _COST:
        return False
    for key in _SHARED:
        expected = str if key in ("pair_ref", "profile") else int
        if type(pair[key]) is not expected or type(cost[key]) is not expected or pair[key] != cost[key]:
            return False
    if (pair["profile"] != "screen74" or pair["principal"] != 500000
            or pair["buy_minimum"] <= 0 or pair["sale_minimum"] <= 0):
        return False
    refs = (pair["pair_ref"], cost["cost_ref"], cost["review_ref"])
    if not all(type(ref) is str and _REFERENCE.fullmatch(ref) for ref in refs) or len(set(refs)) != 3:
        return False
    if (type(cost["validated_ms"]) is not int or type(cost["expires_ms"]) is not int
            or not 0 <= pair["at_ms"] <= cost["validated_ms"] <= review_ms < cost["expires_ms"]):
        return False
    covered = cost["coverage"]
    if (type(covered) is not list or len(covered) != len(_COVERAGE)
            or not all(type(item) is str for item in covered) or set(covered) != _COVERAGE):
        return False
    return (cost["cap_met"] is True and cost["recovery_met"] is True
            and cost["counted_once"] is True and cost["expected_refund_credited"] is False)
