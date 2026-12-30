"""Half-open UTC coverage across all roles and venues, using whole seconds."""
from datetime import date, datetime


def _day(value):
    if type(value) is not str or len(value) != 10 or date.fromisoformat(value).isoformat() != value:
        raise ValueError("Expected YYYY-MM-DD")
    return value


def _instant(value):
    if type(value) is not str or len(value) != 20 or not value.endswith("Z"):
        raise ValueError("Expected YYYY-MM-DDTHH:MM:SSZ")
    parsed = datetime.fromisoformat(value)
    if parsed.isoformat(timespec="seconds") != value[:-1] + "+00:00":
        raise ValueError("Expected YYYY-MM-DDTHH:MM:SSZ")
    return value


def coalesce(windows: list[dict]) -> list[list[str]]:
    """Union overlapping and adjacent calendar ranges, including protected dates."""
    if not isinstance(windows, list):
        raise ValueError("Expected a list of date windows")
    spans = []
    for window in windows:
        if not isinstance(window, dict):
            raise ValueError("Expected a date window")
        start, end = _day(window.get("start")), _day(window.get("end"))
        if start >= end:
            raise ValueError("Window must have positive duration")
        spans.append((start, end))
    merged = []
    for start, end in sorted(spans):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def conflicts(windows: list[dict], start: str, end: str) -> bool:
    """An endpoint shared without any common second is safe from overlap."""
    if _instant(start) >= _instant(end):
        raise ValueError("Proposed interval must have positive duration")
    # Canonical fixed-width UTC strings sort chronologically without rounding.
    return any(start < last + "T00:00:00Z" and first + "T00:00:00Z" < end
               for first, last in coalesce(windows))
