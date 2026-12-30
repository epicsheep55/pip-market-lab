"""Validate a synthetic result in memory. Never read, update or return official counters."""

_FIELDS = frozenset({"mode", "complete_hypothesis", "reason", "verified_trades",
                     "official_credit", "live_authority", "trusted"})
_REASONS = frozenset({"synthetic_complete", "envelope", "selection", "identity",
                      "clocks", "pricing", "costs", "independent"})


def validate(result):
    """Return True for a well-formed report, including a valid negative result.

    A complete synthetic example demonstrates internal consistency only.
    Any missing, additional, wrongly typed or contradictory claim is rejected.
    """
    if (type(result) is not dict or any(type(key) is not str for key in result)
            or result.keys() != _FIELDS):
        raise ValueError("Unexpected synthetic result fields")
    if type(result["mode"]) is not str or result["mode"] != "synthetic-only":
        raise ValueError("Only synthetic output is supported")
    reason = result["reason"]
    if type(reason) is not str or reason not in _REASONS:
        raise ValueError("Unknown synthetic result reason")
    if result["complete_hypothesis"] is not (reason == "synthetic_complete"):
        raise ValueError("Completion flag disagrees with reason")
    for key in ("verified_trades", "official_credit"):
        if type(result[key]) is not int or result[key] != 0:
            raise ValueError("Synthetic records cannot earn credit or count a trade")
    if result["live_authority"] is not False or result["trusted"] is not False:
        raise ValueError("A synthetic example cannot establish authority or trust")
    return True
