"""Shared research vocabulary. Aliases are short labels, never network identifiers."""
from dataclasses import dataclass
from math import isfinite
import re

AGENTS = ("WHALE_TRACKER", "DEV_WATCHER", "RUG_GUARD", "X_SENTIMENT",
          "VOLUME_ANALYST", "LIQUIDITY_WARDEN", "TG_SCANNER", "MIGRATION",
          "POSITION_SIZER", "SNIPER_EXEC", "EXIT_MANAGER", "MACRO_CHIEF")
VETOES = frozenset({"MACRO_CHIEF", "RUG_GUARD"})
APPROVALS = 10


def alias(value):
    return type(value) is str and re.fullmatch(r"[A-Z][A-Z0-9_]{0,19}", value) is not None


def finite(value, low=0, high=10**16):
    return type(value) in (int, float) and low <= value <= high and isfinite(value)


def roster(yes):
    if (type(yes) not in (list, tuple) or any(type(v) is not str for v in yes)
            or len(set(yes)) != len(yes) or not set(yes) <= set(AGENTS)):
        raise ValueError("A ballot must contain distinct named research roles")
    return frozenset(yes)


@dataclass(frozen=True, slots=True)
class Market:
    mint: str
    pair: str
    dex_id: str
    quote_mint: str

    def __post_init__(self):
        values = self.mint, self.pair, self.dex_id, self.quote_mint
        if not all(map(alias, values)) or len(set(values)) != len(values):
            raise ValueError("Use distinct short aliases for a fictional market")


@dataclass(frozen=True, slots=True)
class DepthPoint:
    market: Market
    observed_at: float
    price: float
    liquidity_usd: float
    matched: bool
