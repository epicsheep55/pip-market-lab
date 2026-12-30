"""Every ballot is a plain JSON object. Confidence grades the evidence, not returns."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Awaitable, Callable, TYPE_CHECKING

if TYPE_CHECKING:
    from agents.strength import History

from core.limits import Limits, limits_for
from core.models import Candidate, Plan, Vote


@dataclass(frozen=True, slots=True)
class Context:
    token: Candidate
    plan: Plan
    now: float
    equity: float
    cash: float
    positions: int
    halted: bool = False
    stale: bool = False
    reference_only: bool = False
    # One immutable snapshot travels with the vote across process boundaries.
    # Existing callers without a funded profile keep the fixed limits.
    limits: Limits = field(default_factory=lambda: limits_for({}))
    market: History | None = None


Evaluator = Callable[[Context], Awaitable[Vote]]


def number(x: object, low: float = 0, high: float = 1e20) -> bool:
    return type(x) in (int, float) and low <= x <= high


def fresh(stamp, now: float, limit: int) -> bool:
    return number(stamp) and 0 <= now - stamp <= limit


def vote(agent: str, passed: bool, confidence: int, reason: str) -> Vote:
    return {"agent": agent, "vote": "YES" if passed else "NO",
            "confidence": confidence, "reason": reason}


def missing(agent: str, reason: str) -> Vote:
    return vote(agent, False, 0, reason)
