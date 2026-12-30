"""Current issuer evidence only. No state, history, lookups or application dependencies."""

_TERMS = (
    "bad prior", "adverse", "dumping", "rug linked", "confirmed dump", "liquidity flagged",
    "high risk", "issuer sale", "deployer risk", "creator sale", "creator sold", "flagged prior",
    "unresolved project risk", "still active", "prior launches flagged", "invalid prior risk flag",
)


def family(rugs, dumps, status):
    """Classify a single supplied warning payload. Invalid fields take priority."""
    if not isinstance(status, str):
        return "invalid"
    if any(n is not None and (type(n) is not int or n < 0) for n in (rugs, dumps)):
        return "invalid"
    counted = bool(rugs or dumps)
    lowered = status.lower()
    matched = any(term in lowered for term in _TERMS)
    if counted:
        return "both" if matched else "count"
    return "text" if matched else "none"
