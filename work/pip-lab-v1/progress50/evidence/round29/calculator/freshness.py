"""Check a normalized observation against an explicit scan or review time."""
from collections.abc import Mapping


MAX_SAFE_MS = (1 << 53) - 1
MAX_AGE_MS = 90_000


def fresh(row, at_ms) -> bool:
    """Both source times must be known by the scan and still current at review."""
    if not isinstance(row, Mapping):
        return False
    scan = row.get("at_ms")
    market = row.get("market_ms")
    migration = row.get("migration_ms")
    for value in (at_ms, scan, market, migration):
        if type(value) is not int or not 0 <= value <= MAX_SAFE_MS:
            return False
    oldest = at_ms - MAX_AGE_MS
    return oldest <= market <= scan <= at_ms and oldest <= migration <= scan
