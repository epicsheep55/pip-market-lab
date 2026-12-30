"""Classify supplied PIP-398 change names. No observation or status lookup."""

_GROUPS = (
    ("freshness", frozenset(("freshness",))),
    ("approval", frozenset(("migration", "rug", "macro", "veto"))),
    ("sizing", frozenset(("principal", "fee", "threshold", "amount", "back", "ceiling"))),
    ("route", frozenset(("quote", "quote_reason", "macro_reason", "inferred", "route_also", "exit_skipped"))),
    ("safety", frozenset(("impact_kind", "band", "source", "dex", "same_mint",
                          "same_pool", "base", "side", "confirmed", "covered"))),
)
_OTHERWISE_KNOWN = frozenset(("migration_at",)).union(*(fields for _,fields in _GROUPS))


def topics(changed, size_switch):
    """Preserve the raw changes and return each applicable topic once in fixed order.

    migration_at alone does not say whether freshness changed. The caller keeps
    that raw difference and supplies freshness separately when warranted.
    """
    if type(size_switch) is not bool:
        raise ValueError("Expected an explicit size switch flag")
    if type(changed) not in (list, tuple, set, frozenset) or not all(
            type(name) is str and name and name.strip()==name for name in changed):
        raise ValueError("Expected a collection of nonempty change names")
    names = set(changed)
    if size_switch:
        names.add("principal")
    labels = [topic for topic, fields in _GROUPS if names & fields]
    if names - _OTHERWISE_KNOWN:
        labels.append("other")
    return labels
