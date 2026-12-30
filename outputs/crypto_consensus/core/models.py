"""Shared contracts. Times are Unix seconds, USD amounts are gross, % are points."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, TypedDict

ROLE_NAMES = {
    "WHALE_TRACKER": "Smart Money", "DEV_WATCHER": "Dev Check",
    "RUG_GUARD": "Rug Filter", "X_SENTIMENT": "X Sentiment",
    "VOLUME_ANALYST": "Volume Flow", "LIQUIDITY_WARDEN": "Liq Hunter",
    "TG_SCANNER": "TG Scanner", "MIGRATION": "Migration",
    "POSITION_SIZER": "Size Calc", "SNIPER_EXEC": "Sniper",
    "EXIT_MANAGER": "Exit Manager", "MACRO_CHIEF": "Risk Gate",
}
AGENTS = tuple(ROLE_NAMES)
VETOES = frozenset({"RUG_GUARD", "MACRO_CHIEF"})
APPROVALS = 10
MAX_AGE = 120
GAS_USD = 0.02
SWAP_FEE_PCT = 0.30
MAX_SLIPPAGE_PCT = 1.0


@dataclass(frozen=True, slots=True)
class Candidate:
    mint: str
    symbol: str
    price: float
    observed_at: float
    source: str = "live"  # live or mock
    pair: str = ""
    age_minutes: float | None = None
    liquidity_usd: float | None = None
    volume_5m: float | None = None
    volume_1h: float | None = None
    buys_5m: int | None = None
    sells_5m: int | None = None
    change_5m: float | None = None
    change_1h: float | None = None
    # Real, chronological close prices when available.
    closes: tuple[float, ...] = ()
    mint_disabled: bool | None = None
    freeze_disabled: bool | None = None
    top10_pct: float | None = None
    largest_pct: float | None = None
    contract_safe: bool | None = None
    lp_locked_pct: float | None = None
    creator: str = ""
    whale_net_usd: float | None = None
    whale_wallets: int | None = None
    dev_rugs: int | None = None
    dev_dumps: int | None = None
    social_mentions: int | None = None
    social_velocity_pct: float | None = None
    bot_pct: float | None = None
    wash_pct: float | None = None
    buy_share_pct: float | None = None
    btc_change_pct: float | None = None
    sol_change_pct: float | None = None
    volatility_pct: float | None = None
    macro_at: float | None = None
    audit_at: float | None = None
    notes: tuple[str, ...] = ()
    # Checked independently against the finalized mint. Diagnostics never add votes.
    token_program: str = ""
    mint_check: str = ""
    quote_check: str = ""
    social_at: float | None = None
    dex_id: str = ""
    quote_mint: str = ""
    # Independent evidence. Only aggregate metrics cross the worker boundary.
    x_mentions: int | None = None
    x_velocity_pct: float | None = None
    x_bot_pct: float | None = None
    x_at: float | None = None
    x_status: str = ""
    x_link: str = ""
    x_claims: int | None = None
    x_opinions: int | None = None
    x_unclear: int | None = None
    x_independent: int | None = None
    x_earliest_at: float | None = None
    tg_mentions: int | None = None
    tg_velocity_pct: float | None = None
    tg_bot_pct: float | None = None
    tg_at: float | None = None
    tg_status: str = ""
    tg_link: str = ""
    tg_members: int | None = None
    tg_public_status: str = ""
    tg_independent: int | None = None
    tg_forwarded: int | None = None
    tg_x_copies: int | None = None
    dev_status: str = ""
    dev_at: float | None = None
    dev_prior_launches: int | None = None
    migration_verified: bool | None = None
    migration_at: float | None = None
    migration_status: str = ""
    migration_source: str = ""
    migration_pool: str = ""
    migration_mint: str = ""
    whale_dominance_pct: float | None = None
    flow_wallets: int | None = None
    seller_wallets: int | None = None
    flow_at: float | None = None
    sale_at: float | None = None  # Latest qualifying standalone sale in this pool.
    volume_median_5m: float | None = None
    volume_windows: int | None = None
    volume_status: str = ""
    quote_at: float | None = None
    exit_quote_at: float | None = None
    entry_quote_raw: int | None = None
    tokens_quote_raw: int | None = None
    return_quote_raw: int | None = None
    impact_pct: float | None = None
    quote_pool: str = ""
    quote_mint_in_scope: str = ""
    quote_status: str = ""
    quote_full: bool = False
    # From the independently decoded, finalized mint. Old records carry no scale.
    mint_decimals: int | None = None
    # Only set on the two-leg public preview that checked both USD prices.
    quote_usdc_price: float | None = None


@dataclass(slots=True)
class Batch:
    candidates: list[Candidate] = field(default_factory=list)
    marks: dict[str, float] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    marks_at: float | None = None
    source: str = "unknown"
    quote_times: dict[str, float] = field(default_factory=dict)
    depths: dict[str, float] = field(default_factory=dict)
    charts: dict[str, list[list[float]]] = field(default_factory=dict)
    ticker: list[dict] = field(default_factory=list)
    # Same pool, observation and price for each mint. The deepest pool can change.
    pairs: dict[str, str] = field(default_factory=dict)
    # Fresh discovery snapshots for passive market follow-ups only. These
    # never join the wallet marks, candidates or saved execution evidence.
    research_quotes: tuple[Candidate, ...] = field(default=(), repr=False)


class Vote(TypedDict):
    agent: str
    vote: Literal["YES", "NO"]
    confidence: int
    reason: str


@dataclass(frozen=True, slots=True)
class Plan:
    amount: float  # screening target; mainnet separately checks total debit including costs
    slippage_pct: float
    gas_usd: float = GAS_USD
    fee_pct: float = SWAP_FEE_PCT


@dataclass(frozen=True, slots=True)
class Decision:
    votes: tuple[Vote, ...]
    yes: int
    vetoes: tuple[str, ...]
    approved: bool
    faults: tuple[str, ...] = ()
    binding: tuple[Candidate, Plan] | None = field(default=None, repr=False)
