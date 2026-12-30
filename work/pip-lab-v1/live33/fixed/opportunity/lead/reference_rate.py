"""Unapplied, scan-local guard for a public USD-per-USDC observation.
Use only after successful finalized mint and price response checks.
The caller remains responsible for every eligibility and route check.
"""
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
import math

# Only the proposed fixed preview uses this stricter observation budget.
PREVIEW_DEX_TTL = 90


@dataclass(frozen=True, slots=True)
class Stamp:
    wall: float
    tick_ns: int
    age: int
    date_age: float


@dataclass(frozen=True, slots=True)
class Proof:
    cycle: int
    observation: tuple
    slot: int
    block: int
    raw_usdc: Decimal
    price_clock: Stamp
    mint_clock: Stamp


def _number(x, low=0, high=1e20):
    return type(x) in (int, float) and low <= x <= high and math.isfinite(x)


def _integer(x, limit=2**64):
    return type(x) is int and 0 < x < limit


def _observation(c):
    names = ('mint', 'pair', 'dex_id', 'quote_mint', 'token_program', 'mint_check')
    keys = tuple(getattr(c, k, None) for k in names)
    scale = getattr(c, 'mint_decimals', None)
    price = getattr(c, 'price', None)
    at = getattr(c, 'observed_at', None)
    if (type(getattr(c, 'source', None)) is not str or c.source != 'live'
            or not all(type(x) is str and 0 < len(x) <= 64 and x == x.strip() for x in keys)
            or len({c.mint, c.pair, c.quote_mint}) != 3
            or c.mint_check not in ('verified', 'verified · restricted routes')
            or type(scale) is not int or not 0 <= scale <= 18
            or not _number(price, 1e-20) or not _number(at, 1)):
        return None
    return keys + (scale, price, at)


def _stamp(s, ttl):
    return (type(s) is Stamp and _number(s.wall, 1)
            and type(s.tick_ns) is int and 0 <= s.tick_ns < 2**64
            and type(s.age) is int and 0 <= s.age <= ttl
            and _number(s.date_age, 0, ttl))


def _fresh(s, ttl, now, tick_ns, observed_at):
    if now < s.wall or tick_ns < s.tick_ns:
        return False
    elapsed = max(Fraction(str(now)) - Fraction(str(s.wall)),
                  Fraction(tick_ns - s.tick_ns, 1_000_000_000))
    # The selected DEX observation preceded both responses. Even if the wall
    # clock stalls, advance its age by time spent reading and waiting.
    dex_at_headers = Fraction(str(s.wall)) - Fraction(str(observed_at))
    return (Fraction(str(max(s.age, s.date_age))) + elapsed <= ttl
            and 0 <= dex_at_headers and dex_at_headers + elapsed <= PREVIEW_DEX_TTL)


def capture(c, *, cycle, slot, raw_usdc, block, price_clock, mint_clock):
    """Bind successful public checks to one candidate in the upcoming cycle."""
    observation = _observation(c)
    if (observation is None or not _integer(cycle, 2**53)
            or not _integer(slot) or not _integer(block) or not -180 <= block - slot <= 96
            or not _stamp(price_clock, 60) or not _stamp(mint_clock, 30)
            or type(raw_usdc) not in (int, Decimal)):
        return None
    rate = Decimal(raw_usdc)
    if (not rate.is_finite() or not Decimal('.995') <= rate <= Decimal('1.005')
            or Decimal(str(float(rate))) != rate):
        return None
    return Proof(cycle, observation, slot, block, rate, price_clock, mint_clock)


def reference_usdc(c, proof, *, cycle, now, tick_ns):
    """Return just the USD rate for a still current match, otherwise None."""
    if (type(proof) is not Proof or not _integer(proof.cycle, 2**53)
            or type(proof.observation) is not tuple or type(proof.raw_usdc) is not Decimal
            or not _number(now, 1) or type(tick_ns) is not int or not 0 <= tick_ns < 2**64):
        return None
    expected = capture(c, cycle=cycle, slot=proof.slot, raw_usdc=proof.raw_usdc,
                       block=proof.block, price_clock=proof.price_clock, mint_clock=proof.mint_clock)
    # Dataclass equality alone treats a substituted False or 0.0 as scale 0.
    if (expected is None or len(proof.observation) != len(expected.observation)
            or any(type(a) is not type(b) for a, b in zip(proof.observation, expected.observation))
            or proof != expected):
        return None
    if not (_fresh(proof.price_clock, 60, now, tick_ns, c.observed_at)
            and _fresh(proof.mint_clock, 30, now, tick_ns, c.observed_at)):
        return None
    return float(proof.raw_usdc)
