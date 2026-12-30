"""Clock checks only. A valid time window does not establish a usable market."""
from collections.abc import Mapping
from hashlib import sha256
from pathlib import Path


HELPER_SHA256 = "39fe264954c5442e2c229063363abb2d198a2e9575cc2b8b1c96ad625ab3b0d3"
QUOTE_AGE_MS = 60_000
PAIR_GAP_MS = 12_000


def _verified_helper():
    path = Path(__file__).resolve().parents[2] / "round29/calculator/freshness.py"
    source = path.read_bytes()
    if sha256(source).hexdigest() != HELPER_SHA256:
        raise ValueError("prior freshness helper changed")
    # Load exactly the bytes checked above, once, outside the timing function.
    scope = {"__name__": "_sealed_freshness"}
    exec(compile(source, str(path), "exec"), scope)
    return scope["fresh"], scope["MAX_SAFE_MS"]


_fresh, _MAX_MS = _verified_helper()


def _ms(value):
    return type(value) is int and 0 <= value <= _MAX_MS


def check(market, pair, review_ms) -> bool:
    """Use request times for quote age and spacing. Receipts must precede or match the scan."""
    if not isinstance(market, Mapping) or not isinstance(pair, Mapping):
        return False
    scan = market.get("at_ms")
    if not _fresh(market, scan) or not _fresh(market, review_ms):
        return False
    buy = pair.get("buy_ms")
    buy_received = pair.get("buy_received_ms")
    sale = pair.get("sale_ms")
    sale_received = pair.get("sale_received_ms")
    if not all(_ms(value) for value in (buy, buy_received, sale, sale_received)):
        return False
    if not 0 < buy <= buy_received <= sale <= sale_received <= scan <= review_ms:
        return False
    return sale - buy <= PAIR_GAP_MS and all(
        instant - request <= QUOTE_AGE_MS for instant in (scan, review_ms) for request in (buy, sale)
    )
