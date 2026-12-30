"""Synthetic audit of paired quotes. No feeds, market records or execution."""
from dataclasses import dataclass

# USD units of 1e-11 at USDC parity and SOL $61.29.
U, S = 100_000, 6_129
START_USDC, START_SOL = 7_667_100, 10_000_000  # micro-USDC, lamports
FEE, LOCK = 50_000, 1_521_825  # per leg, combined first two accounts
CAP = min(820_000 * U, (START_USDC * U + START_SOL * S) // 10)
STAKE = (CAP - (LOCK + FEE) * S) // U


@dataclass(frozen=True)
class Snapshot:
    # Canonical instrument order for either direction, see valid_key.
    instrument: tuple
    state: str
    seen: int
    expiry: int


@dataclass(frozen=True)
class Pair:
    buy: Snapshot
    sale: Snapshot
    stake: int
    credit_floor: int  # incremental spendable base atoms, net of withholding
    sell_input: int
    extra_base_debit: int  # only base atoms charged beyond sell_input
    proceeds: int  # minimum quote credit net of route fees, before gas
    fixed_purchase: bool
    fixed_sale: bool


def integer(x, minimum=0):
    return type(x) is int and x >= minimum


def valid_key(key):
    # Network, venue, quote ID, quote decimals, base ID, base decimals.
    return (
        isinstance(key, tuple) and len(key) == 6
        and all(isinstance(k, str) and k.strip() for k in
                (key[0], key[1], key[2], key[4]))
        and key[2] != key[4] and integer(key[3]) and integer(key[5])
    )


def valid(snapshot):
    return (
        isinstance(snapshot, Snapshot) and valid_key(snapshot.instrument)
        and isinstance(snapshot.state, str) and snapshot.state.strip()
        and integer(snapshot.seen) and integer(snapshot.expiry)
        and snapshot.seen < snapshot.expiry
    )


def compare(pair, when, expected):
    """Evidence category, reason, and documentary floor checks if comparable.

    Model limited to first-pair budget. Caller must independently verify the
    expected six-decimal USDC instrument, directions, and charge semantics.
    """
    if (not isinstance(pair, Pair) or not integer(when)
            or not valid(pair.buy) or not valid(pair.sale)
            or not valid_key(expected) or expected[3] != 6):
        return 'unknown', 'metadata', None
    if pair.buy.instrument != expected or pair.sale.instrument != expected:
        return 'mismatch', 'instrument', None
    if type(pair.fixed_purchase) is not bool or type(pair.fixed_sale) is not bool:
        return 'unknown', 'side', None
    if not (pair.fixed_purchase and pair.fixed_sale):
        return 'mismatch', 'not fixed input', None
    if (not all(integer(a, 1) for a in (pair.stake, pair.credit_floor, pair.sell_input))
            or not integer(pair.extra_base_debit)):
        return 'unknown', 'documented units', None
    if pair.stake != STAKE:
        return 'mismatch', 'stake', None
    excess = pair.sell_input + pair.extra_base_debit - pair.credit_floor
    if excess:
        return 'mismatch', ('short' if excess > 0 else 'partial'), None
    if pair.buy.state != pair.sale.state:
        return 'unknown', 'different states', None
    if not all(q.seen <= when < q.expiry for q in (pair.buy, pair.sale)):
        return 'unknown', 'not contemporaneous', None
    if not integer(pair.proceeds):
        return 'unknown', 'proceeds', None
    p, x, f = STAKE * U, pair.proceeds * U, FEE * S
    immediate = 100 * (x - 2 * f) >= 95 * p
    recovery = min(97 * p, 100 * x) - 100 * f > 85 * (p + f + LOCK * S)
    return 'comparable', 'snapshot only', (immediate, recovery)


def reconcile(credited, outcome, debited=None, received=None):
    """Confirmed buy and one charged exit attempt. Prior base inventory excluded."""
    if not integer(credited, 1):
        raise ValueError('confirmed incremental credit required')
    cash = START_USDC - STAKE
    free_gas = START_SOL - LOCK - 2 * FEE
    if outcome == 'settled':
        if not integer(debited, 1) or debited > credited or not integer(received):
            raise ValueError('sale must be funded by this lot with documented credit')
        cash += received
        remaining = credited - debited
    elif outcome in ('failed', 'unconfirmed') and debited is None and received is None:
        remaining = credited if outcome == 'failed' else None
    else:
        raise ValueError('unsupported outcome or contradictory receipt')
    return dict(free_or_lower_usdc=cash, free_lamports=free_gas,
                locked_lamports=LOCK, remaining=remaining,
                free_or_lower_value=cash * U + free_gas * S,
                trading_net=(received - STAKE) * U - 2 * FEE * S if remaining == 0 else None)
