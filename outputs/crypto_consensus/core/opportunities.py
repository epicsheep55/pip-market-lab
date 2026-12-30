"""Scheduling and display hints only. Never issue or rewrite a vote."""
from __future__ import annotations

import math

from agents.common import fresh
from agents.market import ENTRY_READY, accumulation_signal, entry_signal, volume_signal
from agents.proof import dev_complete, migration_problem, recent_sale, volume_complete
from agents.risk import rug_issues
from agents.strength import warning
from core.models import MAX_AGE, Candidate


def next_delay(interval: int, elapsed: float, *, outage=False, approved=False) -> float:
    """Target the next start, leaving headroom even if the previous scan overran."""
    if outage or not math.isfinite(elapsed) or elapsed < 0:
        return float(interval)
    if approved:
        # An entry requires the very same published cycle to stay in "watching"
        # for the signer's checks. Never preempt its full 30-second validity.
        return max(30., interval - elapsed)
    return max(5., interval - elapsed)


def trigger(c: Candidate) -> str:
    try:
        return entry_signal(c)[0]
    except (TypeError, ValueError, ArithmeticError, IndexError):
        return "Invalid price history"


def quote_order(candidates: list[Candidate], deferred: set[int], now: float, *,
                market: bool = False, issuer_warnings: frozenset[str] = frozenset()) -> list[int]:
    """Queue promising pairs first on the single, rate-limited Jupiter client.

    The market roster requires a chart trigger and migration proof. Give
    early turns to pairs that can still meet these checks. The pipeline
    restores ballot order and independently checks every candidate.
    """
    def priority(i):
        c = candidates[i]
        if (i in deferred or c.source != "live" or c.migration_verified is False
                or rug_issues(c, now) or not recent_sale(c, now)):
            return False, -1, False
        ready = trigger(c) == ENTRY_READY
        # Only use evidence already available before fetching either leg.
        # Holder history and the durable warning set are verified again later.
        front = (market and ready and not migration_problem(c, now)
                 and not warning(c) and c.mint not in issuer_warnings)
        score = sum((ready, not market and dev_complete(c, now),
                     volume_complete(c, now) and volume_signal(c),
                     fresh(c.flow_at, now, MAX_AGE) and accumulation_signal(c),
                     c.migration_verified is True))
        return front, score, ready

    return sorted(range(len(candidates)), key=priority, reverse=True)


def opportunity_summary(scans: list[dict], eligible: int | None) -> dict[str, str]:
    ready = sum(t["sniper_trigger"] == ENTRY_READY for t in scans)
    routes = sum(t["quote_coverage"] for t in scans)
    suffix = "route" if routes == 1 else "routes"
    out = {"Sniper entry": f"{ready}/{len(scans)} chart ready · {routes} {suffix} checked"}
    if eligible is not None:
        good = sum(t["quote_coverage"] and not t["vetoes"] and not t["faults"] for t in scans)
        best = max((sum(v["vote"] == "YES" for v in t["votes"]
                        if v["agent"] not in ("X_SENTIMENT", "TG_SCANNER")) for t in scans), default=0)
        out["X selection"] = (f"{eligible}/{len(scans)} eligible · {good} veto-free quotes"
                              f" · best {best}/10 before social")
    return out
