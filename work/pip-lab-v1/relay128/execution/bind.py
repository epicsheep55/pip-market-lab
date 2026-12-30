"""Closed synthetic consistency test. No issuer, clock, external I/O or submission path."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[2] / "progress50/execution"


def pinned(name, digest):
    path = ROOT / name
    if path.resolve() != path or sha256(path.read_bytes()).hexdigest() != digest:
        raise RuntimeError("changed offline dependency")
    return runpy.run_path(str(path))


FIX = pinned("round49/fixtures.py", "6036d60242e02163556bf0892a4e6406b1cc75530f5e68600456ea1898f0a786")
AD = pinned("round57/adapter.py", "b3b7a65f55a0419829fcdcab73f38f8fc5d854da06fc922939f4469500a0ef83")
OLD, NEW = AD["OLD"], AD["NEW"]
# Fixed before fault injection. These attest to fixture bytes only, never source independence.
PINS = {
    1: "90bfcf60b2b945336855f76bc648c834e43be7fa3397ebe540b054722c0c2a29",
    2: "48ce08e79d28094885863bbf082bb10fa26736c508bc7f9abba54ab9dae0feaa",
    3: "a0a459745b907fa7f4f60bd5d1be38720cc7a6e0f31fd5b9fa6734b5ef39d463",
}
KEYS = ("observation", "cycle", "asset", "pool", "network", "venue", "quote", "principal", "review_ms")
SIDES = ("buy", "sale")


def anchor(n):
    offset = (n - 1) * 100000
    return dict(observation=n, cycle=n, asset=1, pool=2, network="solana", venue="pumpswap",
                quote="USDC", principal=500000, origin_ms=1000000 + offset,
                migration_ms=990000 + offset, market_ms=990000 + offset, review_ms=1003000 + offset,
                market_ok=True, migration=True, rug=True, macro=False, veto=True)


def fictional_receipt(n):
    # Hand-entered control. No projection of incoming bytes is used as corroboration.
    start = {1: 1000000, 2: 1100010, 3: 1200000}[n]
    out, lot = ("9074349440601446", "9007199254740996") if n == 3 else ("1000000", "992600")
    return dict(observation=n, cycle=n, asset=1, pool=2, network="solana", venue="pumpswap",
                quote="USDC", principal=500000, review_ms=1003000 + 100000 * (n - 1),
                pair_complete=True, strict_pair=True,
                buy=dict(side="buy", attempt=0, status="ok", input_raw="500000", output_raw=out,
                         minimum_raw=lot, requested_bps=74, reported_bps=74, impact_pp="0.25",
                         requested_ms=start, received_ms=start + 100, expires_ms=None, route_ok=True),
                sale=dict(side="sale", attempt=1, status="ok", input_raw=lot, output_raw="490000",
                          minimum_raw="486374", requested_bps=74, reported_bps=74, impact_pp="0.25",
                          requested_ms=start + 2100, received_ms=start + 2200, expires_ms=None, route_ok=True))


def fixture(n=1):
    if type(n) is not int or n not in PINS:
        raise ValueError("unsupported fixture")
    t = FIX["fixture"]()
    t["batch"] = f"relay-{n}"
    if n == 2:
        for e in t["events"]:
            e["start_ms"] += 10
            e["end_ms"] += 10
    if n == 3:
        b, s = t["events"][:2]
        out = 9074349440601446
        lot = (out * 9926 + 9999) // 10000
        t["candidates"][0]["tokens"] = s["raw"] = lot
        q = json.loads(b["body"])
        q["routePlan"][-1]["swapInfo"]["outAmount"] = q["outAmount"] = str(out)
        q["otherAmountThreshold"] = str(lot)
        b["body"] = FIX["wire"](q)
        q = json.loads(s["body"])
        q["routePlan"][0]["swapInfo"]["inAmount"] = q["inAmount"] = str(lot)
        s["body"] = FIX["wire"](q)
    return dict(trace=t, review=anchor(n), receipt=fictional_receipt(n))


def project(r, q):
    """Project just the legacy fields. Used only for comparison against the earlier checker."""
    packet = {k: r[k] for k in r if k in NEW["ROOT"]}
    packet.update(schema="future-v1", pair_complete=q["pair_complete"], strict_pair=q["strict_pair"])
    for side in SIDES:
        packet[side] = {k: q[side][k] for k in q[side] if k in NEW["LEG"]}
        packet[side].update({k: q[k] for k in NEW["LINK"]})
    return FIX["wire"](packet)


def nine(q):
    return dict(observation=q["observation"], asset=q["asset"], pool=q["pool"],
                review_ms=q["review_ms"], principal=q["principal"], buy_ms=q["buy"]["requested_ms"],
                sale_ms=q["sale"]["requested_ms"], token_units=q["buy"]["minimum_raw"],
                micro_usdc=q["sale"]["minimum_raw"])


def same(actual, expected):
    return type(expected) is type(actual) and actual == expected


def shape(actual, expected):
    return type(actual) is dict and len(actual) == len(expected) and NEW["_shape"](actual, expected.keys())


def reconcile(packet):
    if not NEW["_shape"](packet, {"trace", "review", "receipt"}):
        return "packet_shape"
    r, t, q = packet["review"], packet["trace"], packet["receipt"]
    if not shape(r, anchor(1)):
        return "review_shape"
    n = r["observation"]
    if type(n) is not int or n not in PINS or not all(same(r[k], v) for k, v in anchor(n).items()):
        return "review_anchor"
    if not AD["_bounded"](t) or t["batch"] != f"relay-{n}":
        return "trace_scope"
    if not shape(q, fictional_receipt(n)) or not all(same(q[k], r[k]) for k in KEYS):
        return "receipt_scope"
    c, events = t["candidates"][0], t["events"]
    if c["id"] != "A" or c["buy"] != 0 or c["sale"] != 1:
        return "attempt"
    if q["pair_complete"] is not True or q["strict_pair"] is not True:
        return "completion"
    try:
        # Check semantic consistency before testing against the fixed historical bytes.
        ids, names = OLD["layout"](t)
        OLD["pair"](c, events, ids, names)
    except OLD["ERRORS"]:
        return "queue_or_pair"
    rebuilt = {key: r[key] for key in KEYS}
    rebuilt.update(pair_complete=c["complete"], strict_pair=True)
    for side in SIDES:
        i = c[side]
        event, reported = events[i], q[side]
        try:
            expected, bps = AD["_selected"](event, side)
        except OLD["ERRORS"]:
            return side + "_body"
        # Status and absent expiry are fixed fictional metadata. HTTP 200 supplies neither.
        expected.update(attempt=i, status="ok", reported_bps=bps, expires_ms=None,
                        requested_ms=r["origin_ms"] + event["start_ms"],
                        received_ms=r["origin_ms"] + event["end_ms"])
        rebuilt[side] = expected
        if not shape(reported, expected):
            return side + "_shape"
        for k, v in expected.items():
            if k == "impact_pp":
                x = reported[k]
                if NEW["_impact"](x) is None or Decimal(x) != Decimal(v):
                    return side + "_impact_pp"
            elif not same(reported[k], v):
                return side + "_" + k
    # This also holds coherent rewrites that pass all join predicates.
    adapted = AD["adapt"](t, PINS[n])
    if not adapted["rows"] or not adapted["rows"][0]["body_ok"]:
        return "unbound_trace"
    if not NEW["examine"](project(r, rebuilt), nine(q))["admissible"]:
        return "preliminary_screen"
    return None


def inspect(packet):
    try:
        reason = reconcile(packet)
    except OLD["ERRORS"]:
        reason = "invalid_input"
    return dict(matched=reason is None, reasons=[] if reason is None else [reason], trusted=False,
                live_authority=False, official_credit=0, verified_trades=0, admissible=False,
                calls=0, delay_ms=0)
