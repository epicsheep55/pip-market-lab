"""A deterministic synthetic batch. No market data, filesystem or queue dependencies."""

import hashlib
import json


T = 1_800_000_000_000
START = 100_000
GROUPS = 400
WIDTH = 50
N = GROUPS * WIDTH
GOOD = frozenset((*range(9), 49))
MISSING = (11, 21, 45)  # 11 is a second copy of pool 10. Their sole proof is shared.
REPEAT = (12, 46, 47)


def encode(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def make(i):
    """Slot number fixes treatment. Group number changes ranking inputs."""
    slot = i % WIDTH
    pool = START + i - (slot == 11)
    mint = pool - (slot == 9)
    label = mint - (slot == 14)
    quote = {22: "USDT", 23: "WSOL", 45: "USDT", 48: "WSOL"}.get(slot, "USDC")
    row = {
        "pool": f"P{pool}", "mint": f"S{mint}", "symbol": f"T{label}",
        "ambiguous_symbol": slot in (13, 14), "quote": quote,
        "tvl": str(10_000 + (pool * 7919) % 98_321),
        "volume_24h": str(1_000 + (pool * 3739) % 63_857),
        "observation_ms": T - 2_000, "received_ms": T - 1_500,
    }
    proof = {
        **{key: row[key] for key in ("pool", "mint", "quote")},
        "verified_identity": True, "all_costs": True,
        "buy_ms": T - 1_000, "buy_received_ms": T - 900,
        "sell_ms": T - 500, "sell_received_ms": T - 400,
        "ticket_micro": 620_000, "minimum_micro": 1_000,
        "buy_depth_micro": 1_000_000, "bought_units": 2_300,
        "sell_units": 2_300, "sell_depth_units": 5_000,
        "sale_micro": 620_000, "buy_cost_micro": 1_000,
        "sell_cost_micro": 1_000, "locked_micro": 0,
    }
    if slot == 5:  # Exact observation and buy age boundaries.
        row.update(observation_ms=T - 60_000, received_ms=T - 16_000)
        proof.update(buy_ms=T - 15_000, buy_received_ms=T - 14_900)
    elif slot == 6:
        proof.update(sale_micro=615_800)  # Net shortfall exactly 6,200.
    elif slot == 7:
        proof.update(locked_micro=179_000)  # Exact 800,000 first outlay.
    elif slot == 9:  # Pool 8 on same mint has adequate depth despite lower TVL.
        row.update(tvl="950000")
        proof.update(sell_depth_units=2_299)
    elif slot in (13, 14):
        proof.update(verified_identity=False)
    elif slot == 15:
        row.update(observation_ms=None)
    elif slot == 16:
        row.update(received_ms=None)
    elif slot == 17:
        row.update(observation_ms=T + 1, received_ms=T + 2)
    elif slot == 18:
        row.update(received_ms=T + 1)
    elif slot == 19:
        row.update(observation_ms=T - 60_001)
    elif slot == 20:
        row.update(received_ms=T - 2_001)
    elif 24 <= slot <= 27:
        proof[("buy_ms", "buy_received_ms", "sell_ms", "sell_received_ms")[slot - 24]] = None
    elif slot == 28:
        proof.update(buy_ms=T - 1_501)
    elif slot == 29:
        proof.update(buy_received_ms=T - 1_001)
    elif slot == 30:
        proof.update(sell_ms=T - 901)
    elif slot == 31:
        proof.update(sell_received_ms=T - 501)
    elif slot == 32:
        proof.update(sell_received_ms=T + 1)
    elif slot == 33:
        row.update(observation_ms=T - 60_000, received_ms=T - 16_000)
        proof.update(buy_ms=T - 15_001, buy_received_ms=T - 14_900)
    elif slot == 34:
        proof.update(ticket_micro=620_001)
    elif slot == 35:
        proof.update(minimum_micro=620_001)
    elif slot == 36:
        proof.update(buy_depth_micro=619_999)
    elif slot == 37:
        proof.update(sell_units=2_299)
    elif slot == 38:
        proof.update(sell_depth_units=2_299)
    elif slot == 39:
        proof.update(verified_identity=False)
    elif slot == 40:
        proof.update(all_costs=False)
    elif slot == 41:
        proof.update(locked_micro=179_001)
    elif slot == 42:
        proof.update(sale_micro=615_799)  # One micro-unit beyond the limit.
    elif slot == 43:
        proof.update(sale_micro=612_000)
    elif slot == 44:
        proof.update(buy_cost_micro=180_001)
    if slot in MISSING:
        return row, []
    if slot in REPEAT:
        extra = proof.copy()
        if slot == 46:
            extra["sale_micro"] -= 1
        if slot == 47:
            extra["sell_units"] -= 1
        return row, [proof, extra]
    return row, [proof]


def fixture():
    rows, proofs = [], []
    for i in range(N):
        row, entries = make(i)
        rows.append(row)
        proofs.extend(entries)
    assert len(rows) == len(proofs) == N
    # The two strides are coprime to N. Each visits every offset once.
    ordered = [rows[i * 7_919 % N] for i in range(N)]
    bound = [proofs[(i * 3_739 + 11) % N] for i in range(N)]
    snapshot = encode({"format": "PIP250.1", "mode": "synthetic", "decision_ms": T, "rows": ordered})
    proof = encode({"snapshot_sha256": digest(snapshot), "proofs": bound})
    return snapshot, proof
