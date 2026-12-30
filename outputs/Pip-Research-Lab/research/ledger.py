"""Diagnostic attribution and deduplication. No file exports."""
from .day_bridge import market_read
from .report import fact_check
from .schema import APPROVALS, VETOES, roster


def substitute(yes, trigger):
    """Replace a single role once. Missing evidence cannot add support."""
    return len(roster(yes) - {"X_SENTIMENT"}) + int(trigger is True)


def audit(rows, charts):
    """Count repeated evaluations separately from first qualifying closed bars."""
    rows = tuple(rows)
    fact_check(rows)
    seen = set()
    matching = missing = 0
    for row in sorted(rows, key=lambda r: (r.at, r.market.mint, r.cycle)):
        read = market_read(charts.get(row.market, {}), row.at)
        trigger = (read["setup"] or {}).get("trigger")
        missing += trigger is None
        if substitute(row.yes, trigger) >= APPROVALS and VETOES <= set(row.yes):
            matching += 1
            seen.add((row.market.mint, read["cutoff"]))
    return dict(reviews=len(rows), matching=matching, distinct=len(seen),
                repeated=matching - len(seen), missing_setup=missing)
