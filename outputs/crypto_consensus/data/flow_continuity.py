"""Join strictly overlapping GeckoTerminal samples in memory only.

The public endpoint returns at most the latest 300 trades. It is not a
five-minute archive. When two complete pages agree on the shared interval,
older fills can give a broader *sample* of the same market. A partial page,
gap, new market, outage or conflict breaks the chain. No saved ballots,
quotes, exit evidence, technical bars, or provider switches enter this join.
https://docs.coingecko.com/reference/pool-trades-contract-address
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction

from data.volume_windows import WINDOW

PAGE = 300
_POOLS = 9
_MAX_FILLS = 3 * PAGE
_GAP = 75


class InconsistentTrades(ValueError):
    """Two recent full responses disagree on a fill or its signer."""


@dataclass(frozen=True, slots=True)
class _Fill:
    slot: int
    at: float
    signature: str
    wallet: str
    buy: bool
    amount: Fraction
    legs: tuple[Decimal, Decimal, Decimal | None]


@dataclass(slots=True)
class _Sample:
    identity: tuple[str, ...]
    read_at: float
    observed: float
    rows: dict[str, _Fill]


def _number(value) -> Decimal:
    if isinstance(value, bool) or len(str(value)) > 80:
        raise ValueError("invalid fill")
    n = Decimal(str(value))
    if not n.is_finite() or not 0 < n <= 10**12 or n.adjusted() < -323:
        raise ValueError("invalid fill")
    return n


def _page(fills) -> dict[str, _Fill]:
    # The caller already requires an unfiltered page of 300 accepted,
    # distinct IDs with an executable signature, signer and two real legs.
    rows, times, transactions = {}, {}, {}
    try:
        for uid, t, stamp, buy, _ in fills:
            slot, tx = t["block_number"], t["tx_hash"]
            if (type(slot) is not int or not 0 < slot < 2**64
                    or times.setdefault(slot, stamp) != stamp
                    or transactions.setdefault(tx, slot) != slot):
                return {}
            price = t.get("price_to_in_usd" if buy else "price_from_in_usd")
            legs = (_number(t["from_token_amount"]), _number(t["to_token_amount"]),
                    None if price is None else _number(price))
            rows[uid] = _Fill(slot, stamp, tx, t["tx_from_address"], buy,
                              Fraction(_number(t["volume_in_usd"])), legs)
    except (ValueError, InvalidOperation, KeyError):
        return {}
    if len(rows) != PAGE or len(transactions) < 5:
        return {}
    slots = sorted(times)
    if any(times[a] > times[b] for a, b in zip(slots, slots[1:])):
        return {}
    return rows


def _prefix(old: dict[str, _Fill], new: dict[str, _Fill]) -> dict[str, _Fill]:
    """Require exact overlap, including both boundary slots, in either order."""
    # Do not resolve a disputed signer or offsetting sale by preferring
    # whichever version arrived last. Stand down for this inspection.
    if any(old[uid] != new[uid] for uid in old.keys() & new.keys()):
        raise InconsistentTrades
    previous = {f.signature: (f.slot, f.wallet) for f in old.values()}
    if any(f.signature in previous and previous[f.signature] != (f.slot, f.wallet)
           for f in new.values()):
        raise InconsistentTrades
    start = min(f.slot for f in new.values())
    end = max(f.slot for f in old.values())
    if start >= end or max(f.slot for f in new.values()) < end:
        return {}
    shared = {uid: f for uid, f in old.items() if f.slot >= start}
    if (len({f.signature for f in shared.values()}) < 5
            or shared != {uid: f for uid, f in new.items() if f.slot <= end}):
        return {}
    prefix = {uid: f for uid, f in old.items() if f.slot < start}
    return prefix if len(prefix) + len(new) <= _MAX_FILLS else {}


class FlowHistory:
    """A private, bounded store per HTTP client. Nothing is written to disk."""

    def __init__(self):
        self._pages: OrderedDict[str, _Sample] = OrderedDict()

    def prune(self, now: float):
        for pool, sample in list(self._pages.items()):
            if not 0 <= now - sample.read_at <= _GAP:
                del self._pages[pool]
                continue
            sample.rows = {uid: row for uid, row in sample.rows.items()
                           if 0 <= now - row.at <= WINDOW}
            if not sample.rows:
                del self._pages[pool]

    def discard(self, pool: str):
        self._pages.pop(pool, None)

    def earlier(self, pool, identity, now, observed, fills):
        previous = self._pages.pop(pool, None)
        current = _page(fills)
        if not current:
            return ()
        earlier = {}
        read_at = now
        if (previous and previous.identity == identity
                and 0 < now - previous.read_at <= _GAP and observed > previous.observed):
            earlier = _prefix(previous.rows, current)
            # A repeated latest page can still cover a known earlier sale.
            # Keep that exact overlap without extending its lifetime.
            if earlier and len(earlier) + len(current) == len(previous.rows):
                read_at = previous.read_at
        if len(self._pages) >= _POOLS:
            self._pages.popitem(last=False)
        self._pages[pool] = _Sample(identity, read_at, observed, {**earlier, **current})
        return earlier.values()
