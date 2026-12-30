"""One concurrent evaluation per specialist, then one deterministic ballot count."""
from __future__ import annotations

import asyncio
import time
from dataclasses import replace
from collections.abc import Mapping, Sequence

from agents.common import Context, Evaluator, missing
from agents.registry import VOTERS
from agents.strength import History, qualified, usable, warning
from agents.trade import plan_and_limits
from core.models import AGENTS, APPROVALS, VETOES, Candidate, Decision, Plan, Vote


def valid(v: object, expected: str) -> bool:
    return (isinstance(v, dict) and set(v) == {"agent", "vote", "confidence", "reason"}
            and v["agent"] == expected and v["vote"] in ("YES", "NO")
            and type(v["confidence"]) is int and 0 <= v["confidence"] <= 100
            and isinstance(v["reason"], str) and bool(v["reason"].strip())
            and len(v["reason"]) <= 512)


def tally(votes: Sequence[Vote], faults: Sequence[str] = ()) -> Decision:
    """Never count unknown, duplicate, missing, or malformed votes as support."""
    seen: dict[str, Vote] = {}
    errors = list(faults)
    for item in votes:
        name = item.get("agent") if isinstance(item, dict) else None
        if not isinstance(name, str) or name not in AGENTS or not valid(item, name):
            errors.append("invalid ballot")
        elif name in seen:
            errors.append(f"duplicate {name}")
            seen[name] = missing(name, "Duplicate ballot")
        else:
            seen[name] = dict(item)
    for name in AGENTS:
        if name not in seen:
            seen[name] = missing(name, "Missing ballot")
            errors.append(f"missing {name}")
    ordered = tuple(seen[a] for a in AGENTS)
    yes = sum(v["vote"] == "YES" for v in ordered)
    vetoes = tuple(a for a in AGENTS if a in VETOES and seen[a]["vote"] != "YES")
    return Decision(ordered, yes, vetoes, yes >= APPROVALS and not vetoes and not errors,
                    tuple(errors))


class VotingEngine:
    def __init__(self, voters: Mapping[str, Evaluator] | None = None, timeout: float = 1.0):
        self.voters = dict(VOTERS if voters is None else voters)
        if set(self.voters) != set(AGENTS):
            raise ValueError("Exactly twelve named agents are required")
        if not 0 < timeout <= 20:
            raise ValueError("Invalid agent timeout")
        self.timeout = timeout

    async def _cast(self, name: str, ctx: Context) -> tuple[Vote, str]:
        try:
            async with asyncio.timeout(self.timeout):
                ballot = await self.voters[name](ctx)
                if not valid(ballot, name):
                    raise ValueError("bad ballot")
                return ballot, ""
        except asyncio.CancelledError:
            if asyncio.current_task().cancelling():
                raise
            error = "cancelled"
        except Exception as exc:
            error = type(exc).__name__
        return missing(name, f"Agent error ({error})"), f"{name}: {error}"

    async def evaluate(self, token: Candidate, book: dict,
                       now: float | None = None, *, market: History | None = None) -> tuple[Decision, Plan]:
        now = time.time() if now is None else now
        try:
            plan, limits = plan_and_limits(token, book)
            if not isinstance(book.get("positions"), (list, tuple)):
                raise ValueError("Unverified positions")
        except (ValueError, ArithmeticError):
            # Never replace malformed funded-wallet limits with the fixed budget.
            # Emit explicit missing ballots and a zero target without pretending
            # any worker evaluated an invalid account snapshot.
            plan = Plan(0, 100)
            reason = "Invalid account limits or balances"
            d = tally([missing(name, reason) for name in AGENTS], (reason,))
            return replace(d, binding=(token, plan)), plan
        ctx = Context(token, plan, now, book["equity"], book["cash"], len(book["positions"]),
                      bool(book.get("halt_until")), bool(book.get("stale")),
                      bool(book.get("reference_only")), limits=limits, market=market)
        # Collect even rejected ballots for observability. No trade can be prepared for
        # a broker or committed to the book while votes are being counted.
        results = await asyncio.gather(*(self._cast(name, ctx) for name in AGENTS))
        d = tally([r[0] for r in results], [r[1] for r in results if r[1]])
        if market is not None:
            # Additional entry conditions can only downgrade a completed ballot.
            ok = (qualified(d) and usable(ctx) and market.flagged is False
                  and not warning(token) and not ctx.reference_only)
            d = replace(d, approved=ok)
        return replace(d, binding=(token, plan)), plan
