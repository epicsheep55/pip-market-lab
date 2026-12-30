"""Numeric observations of the existing safety gate. Never an authorization or a vote.

Use the same immutable Candidate and the exact clock sampled for rug_issues.
No parsing of veto messages, IDs, free-form notes, audit payloads or quote labels.
"""
from enum import IntEnum, IntFlag
from typing import NamedTuple


class Cause(IntEnum):
    NONE = 0
    AUDIT_MISSING = 11
    AUDIT_STALE = 12
    AUDIT_INVALID = 13
    MARKET_MISSING = 14
    MARKET_STALE = 15
    MARKET_INVALID = 16
    CONTRACT_UNKNOWN = 20
    CONTRACT_BLOCKED = 21
    MINT_AUTH_UNKNOWN = 22
    MINT_AUTH_BLOCKED = 23
    FREEZE_AUTH_UNKNOWN = 24
    FREEZE_AUTH_BLOCKED = 25
    LARGEST_UNVERIFIED = 30
    LARGEST_HIGH = 31
    TOP10_UNVERIFIED = 32
    TOP10_HIGH = 33
    DISTRIBUTION_INCONSISTENT = 34
    LOCK_UNVERIFIED = 40
    LOCK_LOW = 41
    DEPTH_UNVERIFIED = 42
    DEPTH_LOW = 43
    AGE_UNVERIFIED = 44
    AGE_LOW = 45
    DEPLOYER_RISK = 50
    MIGRATION_REJECTED = 60
    CLOCK_INVALID = 98
    UNAVAILABLE = 99


class Evidence(IntFlag):
    CLEAR = 0
    MISSING = 1
    ADVERSE = 2
    UNCERTAIN = 4


class Mint(IntEnum):
    UNKNOWN = 0
    VERIFIED = 1
    UNVERIFIED = 2
    BLOCKED = 3


class Migration(IntEnum):
    UNKNOWN = 0
    VERIFIED = 1
    REJECTED = 2
    INVALID = 3


class Safety(NamedTuple):
    first: Cause
    issues: tuple[Cause, ...]
    evidence: Evidence
    mint: Mint
    migration: Migration


def _number(x, low=0, high=1e20):
    # agents.common.number excludes bool and subclasses.
    if type(x) is int or type(x) is float:
        return low <= x <= high
    # The gate uses tuple membership. A class can redefine type comparison and
    # spoof a scalar there. Abstain without invoking its custom comparison.
    if type.__getattribute__(type(type(x)), '__eq__') is not type.__eq__:
        raise TypeError
    return False


def _mint(value):
    # Exact constants from verify_mints and the screen exception handler only.
    if type(value) is not str or not 0 < len(value) <= 48:
        return Mint.UNKNOWN
    if value in ('verified', 'verified · restricted routes'):
        return Mint.VERIFIED
    if value in ('program mismatch', 'unsupported quote asset', 'unsupported trading venue',
                 'blocked mint', 'blocked mint or extensions'):
        return Mint.BLOCKED
    if value in ('unverified', 'unavailable', 'invalid endpoint', 'on cooldown',
                 'rate limited', 'inconsistent RPC response', 'invalid RPC response',
                 'stale or invalid response', 'oversized response', 'invalid response',
                 'invalid or duplicate mint'):
        return Mint.UNVERIFIED
    if (len(value) == 8 and value[:5] == 'HTTP ' and value[5:].isascii()
            and value[5:].isdecimal() and '100' <= value[5:] <= '599' and value[5:] not in ('200', '429')):
        return Mint.UNVERIFIED
    return Mint.UNKNOWN


def _migration(value):
    if value is False:
        return Migration.REJECTED
    if value is True:
        return Migration.VERIFIED
    return Migration.UNKNOWN if value is None else Migration.INVALID


def _unknown(reason):
    return Safety(reason, (reason,), Evidence.UNCERTAIN, Mint.UNKNOWN, Migration.UNKNOWN)


def diagnose(candidate, now):
    """Return observations only. Incomplete objects and invalid clocks stay unclassified."""
    if (type(now) is not int and type(now) is not float) or not _number(now):
        return _unknown(Cause.CLOCK_INVALID)
    try:
        return _diagnose(candidate, now)
    except Exception:
        # A telemetry failure must never alter the decision or echo arbitrary data.
        return _unknown(Cause.UNAVAILABLE)


def at_gate(candidate, now, *, issue_count, stopped):
    """Attach only to an actual decision with its original count, boolean and time."""
    if type(issue_count) is not int or not 0 <= issue_count <= 12 or type(stopped) is not bool:
        return _unknown(Cause.UNAVAILABLE)
    result = diagnose(candidate, now)
    if result.first in (Cause.UNAVAILABLE, Cause.CLOCK_INVALID):
        return result
    rug_count = len(result.issues) - int(result.migration is Migration.REJECTED)
    if issue_count != rug_count or stopped is not bool(result.issues):
        return _unknown(Cause.UNAVAILABLE)
    return result


def _diagnose(c, now):
    issues = []
    evidence = Evidence.CLEAR
    mint = _mint(getattr(c, 'mint_check', None))
    migration = _migration(c.migration_verified)

    def add(code, kind):
        nonlocal evidence
        issues.append(code)
        evidence |= kind

    def unverified(value):
        return Evidence.MISSING if value is None else Evidence.MISSING | Evidence.UNCERTAIN

    def freshness(value, ttl, missing, stale, invalid):
        if value is None:
            add(missing, Evidence.MISSING)
        elif not _number(value) or now - value < 0:
            add(invalid, unverified(value))
        elif now - value > ttl:
            add(stale, Evidence.MISSING)

    freshness(c.audit_at, 600, Cause.AUDIT_MISSING, Cause.AUDIT_STALE, Cause.AUDIT_INVALID)
    freshness(c.observed_at, 120, Cause.MARKET_MISSING, Cause.MARKET_STALE, Cause.MARKET_INVALID)

    for value, unknown, blocked in (
        (c.contract_safe, Cause.CONTRACT_UNKNOWN, Cause.CONTRACT_BLOCKED),
        (c.mint_disabled, Cause.MINT_AUTH_UNKNOWN, Cause.MINT_AUTH_BLOCKED),
        (c.freeze_disabled, Cause.FREEZE_AUTH_UNKNOWN, Cause.FREEZE_AUTH_BLOCKED),
    ):
        if value is False:
            # These fail-closed flags also absorb incomplete or malformed inputs.
            kind = Evidence.UNCERTAIN
            if blocked is Cause.CONTRACT_BLOCKED and mint is Mint.UNVERIFIED:
                kind |= Evidence.MISSING
            add(blocked, kind)
        elif value is not True:
            add(unknown, unverified(value))

    largest, top = c.largest_pct, c.top10_pct
    inconsistent = (_number(largest) and _number(top)
                    and not largest <= top <= 10 * largest + 1e-6)
    for value, limit, missing, high in (
        (largest, 10, Cause.LARGEST_UNVERIFIED, Cause.LARGEST_HIGH),
        (top, 40, Cause.TOP10_UNVERIFIED, Cause.TOP10_HIGH),
    ):
        if not _number(value, 1e-12, 100):
            add(missing, unverified(value))
        elif value > limit:
            add(high, Evidence.UNCERTAIN if inconsistent else Evidence.ADVERSE)
    if inconsistent:
        add(Cause.DISTRIBUTION_INCONSISTENT, Evidence.UNCERTAIN)

    for value, floor, maximum, missing, low in (
        (c.lp_locked_pct, 99, 100, Cause.LOCK_UNVERIFIED, Cause.LOCK_LOW),
        (c.liquidity_usd, 25_000, 1e20, Cause.DEPTH_UNVERIFIED, Cause.DEPTH_LOW),
        (c.age_minutes, 10, 1e20, Cause.AGE_UNVERIFIED, Cause.AGE_LOW),
    ):
        if not _number(value, 0, maximum):
            add(missing, unverified(value))
        elif value < floor:
            add(low, Evidence.ADVERSE)

    # The original test allows a positive float. Only a valid count supports the stronger label.
    creator = Evidence.CLEAR
    for value in (c.dev_rugs, c.dev_dumps):
        if _number(value) and value > 0:
            creator |= (Evidence.ADVERSE if type(value) is int and value <= 1_000_000_000
                        else Evidence.UNCERTAIN)
    if creator:
        add(Cause.DEPLOYER_RISK, creator)

    # Retain an explicit rejection even when earlier rug issues short-circuited the OR.
    if migration is Migration.REJECTED:
        add(Cause.MIGRATION_REJECTED, Evidence.ADVERSE)
    return Safety(issues[0] if issues else Cause.NONE, tuple(issues), evidence, mint, migration)
