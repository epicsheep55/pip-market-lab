"""Offline synthetic sale controls. Only the public trial and local adapter are imported."""
from copy import deepcopy
from dataclasses import fields, replace
from datetime import UTC, datetime
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[2] / "operator/trial01"
for root in (HERE.parent, TRIAL):
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))

from agents.proof import recent_sale
from core.models import Candidate
from data import evidence

assert Path(evidence.__file__).resolve() == TRIAL / "data/evidence.py"
NOW = 1_800_000_000
# Zero-prefixed, nonzero fixture labels accepted by the provider-format parser.
MINT, POOL, CREATOR, OTHER = ("1" * 31 + i for i in "2345")
SELLERS = tuple("1" * 31 + i for i in "6789ABCDE")
BASE = Candidate(MINT, "FIXTURE", 1., NOW - 1, creator=CREATOR, pair=POOL,
                 quote_mint=evidence.USDC, dex_id="pumpswap", contract_safe=True,
                 dev_dumps=None, dev_rugs=2, wash_pct=11., whale_net_usd=-4., flow_wallets=7,
                 seller_wallets=9, flow_at=NOW, sale_at=NOW, audit_at=NOW - 5)


def fill(i, *, buy=False, age=5, signer=None, usd="1", tx=None, **extra):
    src, dst = (evidence.USDC, MINT) if buy else (MINT, evidence.USDC)
    return {"type": "trade", "id": str(i), "pool_address": POOL, "attributes": {
        "pool_address": POOL, "block_timestamp": datetime.fromtimestamp(NOW - age, UTC).isoformat(),
        "tx_hash": "1" * 63 + "23456789ABCDEFGH"[i if tx is None else tx],
        "tx_from_address": signer or SELLERS[i % len(SELLERS)], "kind": "buy" if buy else "sell",
        "from_token_address": src, "to_token_address": dst, "volume_in_usd": usd,
        "from_token_amount": "1", "to_token_amount": "2", "is_anomalous": False, **extra}}


def _controls():
    recent = [fill(i, age=i+1) for i in range(5)]
    buys = [fill(i, buy=True, age=2) for i in range(5)]
    independent = (5, NOW-1, NOW-1)
    absent = (None, None, None)
    buys_only = (0, NOW-2, None)
    split = [fill(7, signer=CREATOR, usd="124.999"), fill(8, signer=CREATOR, usd="125.001")]
    yield "five_sales", BASE, recent, independent, None
    yield "duplicate", BASE, recent + [deepcopy(recent[0])], independent, None
    yield "four_transactions", BASE, recent[:4], absent, None
    yield "one_signer", BASE, [fill(i, signer=SELLERS[0]) for i in range(5)], (1, NOW-5, NOW-5), None
    yield "creator_only", BASE, [fill(i, signer=CREATOR) for i in range(5)], (0, NOW-5, None), None
    yield "split_threshold", BASE, split, absent, 1
    yield "below_threshold", BASE, split[:1] + [fill(8, signer=CREATOR, usd="125")], absent, None
    yield "shared_buy", BASE, buys + [fill(5, tx=0, signer=SELLERS[0], age=1)], (0, NOW-1, None), None
    yield "wrong_pool", BASE, buys + [fill(5, pool_address=OTHER)], buys_only, None
    yield "envelope_conflict", BASE, buys + [fill(5), fill(5) | {"pool_address": OTHER}], buys_only, None
    yield "quote_mismatch", BASE, buys + [fill(5, to_token_address=OTHER)], buys_only, None
    yield "fresh_boundary", BASE, buys + [fill(5, age=120)], (1, NOW-2, NOW-120), None
    yield "old_sale_fresh_buy", BASE, buys + [fill(5, age=121)], buys_only, None
    yield "future_sale", BASE, buys + [fill(5, age=-1)], buys_only, None
    yield "unexecuted", BASE, buys + [fill(5, from_token_amount="0")], buys_only, None
    yield "invalid_usd", BASE, buys + [fill(5, usd="NaN")], absent, None
    yield "retained_warning", replace(BASE, dev_dumps=3), recent + split, independent, 3
    yield "empty_after_warning", replace(BASE, dev_dumps=2), [], absent, 2
    yield "stale_candidate", replace(BASE, observed_at=NOW-121), recent + split, absent, 1
    yield "future_candidate", replace(BASE, observed_at=NOW+1), recent, absent, None


def verify(adapter=None):
    outcomes = {}
    for name, c, rows, wanted, warning in _controls():
        original = deepcopy(rows)
        raw, _ = evidence._tape(rows, c.mint, c.creator, set(), NOW, {}, pool=c.pair, quote=c.quote_mint)
        # Candidate-clock rejection is applied by the consumer after parsing the tape.
        parsed = (raw.get("seller_wallets"), raw.get("flow_at"), raw.get("sale_at"))
        if name in ("stale_candidate", "future_candidate"):
            assert parsed == (5, NOW-1, NOW-1), (name, parsed)
        else:
            assert parsed == wanted, (name, parsed, wanted)
        adverse = max(c.dev_dumps or 0, raw.get("dev_dumps", 0)) or c.dev_dumps
        assert adverse == warning, name
        expected = replace(c, seller_wallets=wanted[0], flow_at=wanted[1], sale_at=wanted[2], dev_dumps=warning)
        assert recent_sale(expected, NOW) is bool(wanted[0]), name
        if name == "fresh_boundary":
            assert not recent_sale(expected, NOW + .001)
        if adapter is not None:
            result = adapter(c, rows, NOW)
            for field in fields(expected):
                got, want = getattr(result, field.name), getattr(expected, field.name)
                assert got == want and (type(got) is type(want) or field.name in ("sale_at", "flow_at")), (
                    name, field.name, got, want)
        assert original == rows, name
        outcomes[name] = dict(sellers=wanted[0], recent=bool(wanted[0]), dev_dumps=warning)
    return outcomes


def alias_control():
    """An alias affects history only if supplied. No additional lookup is performed."""
    rows = [fill(i, buy=True, age=2) for i in range(5)] + [fill(6, signer=OTHER, age=1)]
    counts = []
    for alias in ("", OTHER):
        tape, _ = evidence._tape(rows, MINT, CREATOR, set(), NOW, {}, pool=POOL,
                                 quote=BASE.quote_mint, alias=alias)
        counts.append(tape["seller_wallets"])
    assert counts == [1, 0]
    return dict(no_alias=counts[0], known_alias=counts[1])


def run():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    from public_observations import _with_sales
    assert Path(sys.modules["public_observations"].__file__).resolve() == HERE.parent / "public_observations.py"
    return verify(_with_sales)


if __name__ == "__main__":
    import json
    print(json.dumps({"controls": run(), "alias": alias_control()}, sort_keys=True))
