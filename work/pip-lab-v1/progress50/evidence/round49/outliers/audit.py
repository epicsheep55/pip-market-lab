"""Compare two supplied anonymous observations. No clock or status inference."""

FIELDS = (
    "dex", "confirmed", "source", "same_mint", "same_pool", "covered",
    "migration", "rug", "macro", "veto", "quote", "route_also", "exit_skipped",
    "quote_reason", "macro_reason", "inferred", "base", "impact_kind", "band",
    "side", "migration_at",
)
_ABSENT = object()


def changes(previous, row, previous_age, age):
    """Return changed fields in fixed order, then any supplied freshness change.

    The caller owns row identity, completeness, validation and age classification.
    A missing key differs from an explicit unknown value.
    """
    changed = []
    for name in FIELDS:
        before, after = previous.get(name, _ABSENT), row.get(name, _ABSENT)
        if type(before) is not type(after) or before != after:
            changed.append(name)
    if previous_age != age:
        changed.append("freshness")
    return changed
