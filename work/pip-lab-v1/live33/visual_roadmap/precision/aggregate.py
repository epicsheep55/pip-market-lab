"""Validate a single operator-supplied aggregate without reading external state."""

_FIELDS = ("cycle", "reports", "candidates", "checked", "pairs")
_RELEASE_CYCLE = 17683


def validate(record: object) -> dict[str, int] | None:
    """Return a fresh five-field aggregate, or None for missing or invalid input."""
    if type(record) is not dict or len(record) != len(_FIELDS):
        return None
    for key, value in record.items():
        if type(key) is not str or key not in _FIELDS or type(value) is not int:
            return None
    cycle, reports, candidates, checked, pairs = (record[key] for key in _FIELDS)
    if cycle <= _RELEASE_CYCLE or not 0 <= reports <= candidates <= 6:
        return None
    if not 0 <= pairs <= checked <= candidates:
        return None
    return {key: record[key] for key in _FIELDS}
