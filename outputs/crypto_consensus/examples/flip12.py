"""Run `python -m examples.flip12` for the two fictional FLIP12 page 6 cases.

Only the ballot counter is shared with Pip. The findings below are supplied
by the exercise, and its observations are used as illustrative cutoffs.
All dollar inputs are integer cents. There is no account, clock or data feed.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from agents.common import vote
from core.models import AGENTS, ROLE_NAMES, Decision
from core.voting_engine import tally


@dataclass(frozen=True)
class Snapshot:
    tracked_wallets: int = 3
    net_units: int = 800
    largest_share_max_pct: int = 40
    developer_clear: bool = True
    powers_disabled: bool = True
    pool_active_locked: bool = True
    migration_matches: bool = True
    volume: int = 3000
    median: int = 1500
    wallets: int = 20
    independent_x: bool = False
    independent_tg: bool = False
    cash: int = 10000
    position_cap: int = 500
    loss_allowance: int = 500
    trigger: int = 100
    units: int = 4
    entry: int = 100
    fee: int = 0
    slippage_bps: int = 0
    slippage_cap_bps: int = 100
    exit_units: int = 4
    exit_price: int = 98
    entry_age: int = 10
    exit_age: int = 10
    max_age: int = 60
    target: int = 110
    stop: int = 95
    time_limit_min: int = 10


@dataclass(frozen=True)
class PaperResult:
    decision: Decision
    cost: int
    cash: int
    open_units: int


def usd(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


def replay(s: Snapshot = Snapshot()) -> PaperResult:
    """Evaluate one supplied snapshot. No later quote means no recorded sale."""
    debit = s.units * s.entry + s.fee
    size_ok = s.fee >= 0 and 0 < debit <= min(s.cash, s.position_cap, s.loss_allowance)
    entry_ok = (0 <= s.entry_age <= s.max_age and 0 < s.entry <= s.trigger
                and 0 <= s.slippage_bps <= s.slippage_cap_bps and s.units > 0)
    fresh_exit = 0 <= s.exit_age <= s.max_age
    full_exit = s.exit_units == s.units and s.exit_price > 0
    exit_plan = 0 < s.stop < s.exit_price < s.target and s.time_limit_min > 0
    safety = s.powers_disabled and s.pool_active_locked
    exit_problem = ""
    if not fresh_exit:
        exit_problem = f"Exit quote age {s.exit_age}s outside 0 to {s.max_age}s"
    elif not full_exit:
        exit_problem = "Missing full exit quote"
    blockers = [
        (fresh_exit and full_exit, exit_problem),
        (exit_plan, "Invalid exit plan or exit trigger already reached"),
        (safety and s.developer_clear, "Unresolved safety issue"),
        (s.migration_matches, "Pool mismatch"),
        (size_ok, "Cost exceeds a limit or is invalid"),
        (entry_ok, "Entry conditions failed"),
    ]
    failures = [reason for passed, reason in blockers if not passed]
    checks = {
        "WHALE_TRACKER": (s.tracked_wallets >= 3 and s.net_units > 0
                          and s.largest_share_max_pct <= 40, "Tracked buying and concentration"),
        "DEV_WATCHER": (s.developer_clear, "Developer history"),
        "RUG_GUARD": (safety, "Disabled powers and locked active pool"),
        "X_SENTIMENT": (s.independent_x, "Independent X source" if s.independent_x
                         else "Only copies of the unverified claim on X"),
        "VOLUME_ANALYST": (s.volume > s.median > 0 and s.wallets >= 20,
                           f"{s.volume} volume vs {s.median} median across {s.wallets} wallets"),
        "LIQUIDITY_WARDEN": (entry_ok and fresh_exit and full_exit,
                             exit_problem or "Two-way quote checks"),
        "TG_SCANNER": (s.independent_tg, "Independent Telegram source" if s.independent_tg
                       else "Only copies of the unverified claim on Telegram"),
        "MIGRATION": (s.migration_matches, "Pool matches the migration record"),
        "POSITION_SIZER": (size_ok, f"Complete loss including entry fee would cost {usd(debit)}"),
        "SNIPER_EXEC": (entry_ok, "Entry trigger, age and slippage checks"),
        "EXIT_MANAGER": (exit_plan and fresh_exit and full_exit,
                         exit_problem or "Exit plan and full-quantity check"),
        "MACRO_CHIEF": (not failures, ", ".join(failures) or "All critical checks passed"),
    }
    # Confidence describes a deterministic check on the given facts.
    decision = tally([vote(name, passed, 100, reason) for name, (passed, reason) in checks.items()])
    cost = debit if decision.approved else 0
    return PaperResult(decision, cost, s.cash - cost, s.units if decision.approved else 0)


def main() -> None:
    print("FLIP12 page 6 | Fictional paper example | Two independent runs")
    original = Snapshot()
    for s in (original, replace(original, exit_age=90)):
        result = replay(s)
        d = result.decision
        print(f"\nExit quote age {s.exit_age}s | Limit {s.max_age}s | {d.yes}/{len(AGENTS)} YES")
        for ballot in d.votes:
            label = ROLE_NAMES[ballot["agent"]]
            print(f"  {label:<14} {ballot['vote']:<3}  {ballot['reason']}")
        if d.approved:
            print(f"Paper entry of {result.open_units} units at {usd(s.entry)} each. "
                  f"Cost {usd(result.cost)}. Cash {usd(result.cash)}.")
            print(f"Still open. Exit at {usd(s.target)}, {usd(s.stop)} or {s.time_limit_min} minutes. "
                  "No later quote supplied.")
        else:
            vetoes = ", ".join(ROLE_NAMES[name] for name in d.vetoes)
            print(f"{vetoes} veto. No paper entry. Cash {usd(result.cash)}.")


if __name__ == "__main__":
    main()
