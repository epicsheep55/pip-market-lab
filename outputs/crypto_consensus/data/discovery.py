"""GeckoTerminal supplies discovery leads only. Reprice every mint independently."""
from __future__ import annotations

from datetime import datetime

from solders.pubkey import Pubkey

NETWORK = "https://api.geckoterminal.com/api/v2/networks/solana"
SKIP = frozenset({
    "11111111111111111111111111111111",
    "So11111111111111111111111111111111111111112",  # wrapped SOL
    "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v",  # native USDC
})
PAGE = 20
MIN_AGE = 600
MAX_AGE = 1800
CAPACITY = 512  # Covers ten minutes of new pages even at the 30-second scan interval.
PER_SCAN = 30


def leads(payload, now: float, *, launches: bool) -> dict[str, float]:
    """Read only the Solana base mint and, for launches, a timezone-aware creation time."""
    rows = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise ValueError("Malformed pool list")
    result = {}
    for row in rows[:PAGE]:
        try:
            if row["type"] != "pool" or not row["id"].startswith("solana_"):
                continue
            token = row["relationships"]["base_token"]["data"]
            if token["type"] != "token" or not token["id"].startswith("solana_"):
                continue
            mint = token["id"][7:]
            if not 32 <= len(mint) <= 44 or mint in SKIP or str(Pubkey.from_string(mint)) != mint:
                continue
            created = now
            if launches:
                stamp = datetime.fromisoformat(row["attributes"]["pool_created_at"])
                if stamp.tzinfo is None:
                    continue
                created = stamp.timestamp()
                if not 0 <= now - created < MAX_AGE:
                    continue
            result[mint] = min(created, result.get(mint, created))
        except (KeyError, AttributeError, TypeError, ValueError, OverflowError, OSError):
            continue
    return result


class LaunchQueue:
    """Remember young mints through page turnover. Store no prices, scores or approvals."""

    def __init__(self):
        self.pending: dict[str, tuple[float, float]] = {}

    def due(self, launches: dict[str, float], excluded: set[str], now: float) -> list[str]:
        # A repeated page must not extend a launch's lifetime or reset its turn.
        for mint, created in launches.items():
            self.pending.setdefault(mint, (created, 0.0))
        self.pending = {m: pair for m, pair in self.pending.items() if 0 <= now - pair[0] < MAX_AGE}
        if len(self.pending) > CAPACITY:
            oldest = sorted(self.pending, key=lambda m: self.pending[m][0])
            for mint in oldest[:-CAPACITY]:
                del self.pending[mint]
        ready = [m for m, (created, _) in self.pending.items()
                 if now - created >= MIN_AGE and m not in excluded]
        # First cover newly eligible mints, then rotate for subsequent price checks.
        ready.sort(key=lambda m: self.pending[m][::-1])
        selected = ready[:PER_SCAN]
        for mint in selected:
            self.pending[mint] = self.pending[mint][0], now
        return selected
