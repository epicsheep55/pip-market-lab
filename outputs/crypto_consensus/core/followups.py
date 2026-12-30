"""Prospective, read-only market follow-up. This never simulates a fill.

Track each mint once per scanner process, on the first sizing-approved
two-way quote with both risk votes and a complete live ballot. Whether it
earned 10 votes is recorded separately. No calls, trade state or cache writes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from statistics import median

from agents.common import fresh, number
from agents.proof import quote_problem
from core.models import Candidate, Plan, MAX_AGE
from core.voting_engine import tally

_LIMIT = 512
_HORIZONS = (300, 900)


def identity(c):
    if not isinstance(c, Candidate) or c.source != "live":
        return None
    parts = (c.mint, c.pair, c.dex_id, c.quote_mint)
    if (not all(isinstance(x, str) and 0 < len(x) <= 64 for x in parts)
            or c.mint == c.pair or c.dex_id not in ("raydium", "pumpswap")):
        return None
    return parts


@dataclass(slots=True)
class _Point:
    key: tuple
    at: float
    price: float
    gap_pct: float
    approved: bool
    observed: dict = field(default_factory=dict)
    first: dict = field(default_factory=dict)


def public_followups(value):
    """One-way aggregate. Untrusted, unknown and absent fields cannot become zero."""
    if not isinstance(value, dict):
        return None
    n = value.get("tokens")
    if type(n) is not int or not 0 < n <= _LIMIT:
        return None
    approvals, gap = value.get("approvals"), value.get("median_gap_pct")
    if (type(approvals) is not int or not 0 <= approvals <= n
            or not number(gap, -1e22, 100)):
        return None
    safe = dict(tokens=n, approvals=approvals, median_gap_pct=gap)
    for field_name in ("five", "fifteen"):
        d = value.get(field_name)
        if not isinstance(d, dict):
            return None
        due, matched, higher, move = (d.get(k) for k in ("due", "matched", "higher", "median_move_pct"))
        if (not all(type(x) is int for x in (due, matched, higher))
                or not 0 <= higher <= matched <= due <= n
                or "median_move_pct" not in d
                or (not matched and move is not None)
                or (matched and not number(move, -100, 1e44))
                or (matched and 2 * higher > matched and move <= 0)
                or (matched and 2 * higher < matched and move > 0)):
            return None
        safe[field_name] = dict(due=due, matched=matched, higher=higher, median_move_pct=move)
    return safe if safe["five"]["due"] >= safe["fifteen"]["due"] else None


class FollowUps:
    def __init__(self):
        self._samples = {}
        self._clock = 0

    def start(self, row, c):
        key = identity(c)
        if (not key or len(self._samples) >= _LIMIT or c.mint in self._samples
                or not isinstance(row, dict) or row.get("source") != "live"
                or row.get("mint") != c.mint or row.get("price") != c.price
                or row.get("roster") != "flip12-v1" or row.get("faults") not in ([], ())
                or row.get("reference_only") is not False or row.get("quote_coverage") is not True
                or row.get("vetoes") not in ([], ()) or not isinstance(row.get("votes"), (list, tuple))):
            return
        at = row.get("at")
        entry, returned = c.entry_quote_raw, c.return_quote_raw
        if (not number(at, 1, 1e11) or at < self._clock or not number(c.price, 1e-20)
                or not fresh(c.observed_at, at, MAX_AGE)
                or quote_problem(c, Plan(row.get("amount"), 0), at)):
            return
        decision = tally(row["votes"])
        if (decision.vetoes or decision.faults or decision.approved is not row.get("approved")
                or type(row.get("yes")) is not int or row["yes"] != decision.yes
                or not any(v["agent"] == "POSITION_SIZER" and v["vote"] == "YES"
                           and "No verified wallet session" not in v["reason"] for v in decision.votes)):
            return
        self._samples[c.mint] = _Point(key, at, c.price, 100 * (entry - returned) / entry,
                                      decision.approved)
        self._clock = at

    def measure(self, candidates, now):
        if not number(now, 1, 1e11) or now < self._clock:
            return None
        self._clock = now
        if not self._samples:
            return None
        prices = {}
        conflicts = set()
        for c in candidates:
            key = identity(c)
            if not key or c.mint not in self._samples or not fresh(c.observed_at, now, MAX_AGE):
                continue
            p = self._samples[c.mint]
            if key != p.key or not number(c.price, 1e-20):
                continue
            values = prices.setdefault(key, {})
            if c.observed_at in values and values[c.observed_at] != c.price:
                conflicts.add((key, c.observed_at))
            else:
                values[c.observed_at] = c.price
        points = list(self._samples.values())
        for p in points:
            values = prices.get(p.key)
            if not values:
                continue
            for h in _HORIZONS:
                # Require both receipt and observation during the same minute.
                if not p.at + h <= now < p.at + h + 60:
                    continue
                if h not in p.first:
                    stamp = min((t for t in values if p.at + h <= t <= now), default=None)
                    if stamp is None:
                        continue
                    p.first[h] = stamp, values[stamp]
                    p.observed[h] = 100 * ((values[stamp] - p.price) / p.price)
                stamp, mark = p.first[h]
                if (p.key, stamp) in conflicts or (stamp in values and values[stamp] != mark):
                    # No later favorable observation can replace a conflicted one.
                    p.observed.pop(h, None)

        def interval(h):
            # Report the whole cohort only once each collection window closes.
            due = [p for p in points if now >= p.at + h + 60]
            moves = [p.observed[h] for p in due if h in p.observed]
            return dict(due=len(due), matched=len(moves), higher=sum(x > 0 for x in moves),
                        median_move_pct=median(moves) if moves else None)

        return public_followups(dict(tokens=len(points), approvals=sum(p.approved for p in points),
                                     median_gap_pct=median(p.gap_pct for p in points),
                                     five=interval(300), fifteen=interval(900)))
