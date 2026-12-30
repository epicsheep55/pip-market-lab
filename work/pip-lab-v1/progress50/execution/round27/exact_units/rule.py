"""Bind quote evidence to its exact quantities without inferring fees."""
from decimal import Decimal
from hashlib import sha256
import json
import math

SOURCE = "https://api.jup.ag/swap/v2/order"

USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
MAX = (1 << 64) - 1


def _require(condition, code):
    if not condition:
        raise ValueError(code)


def _amount(n):
    return type(n) is int and 1 <= n <= MAX


def _timestamp(v):
    return (type(v) is int and v > 0) or (type(v) is float and math.isfinite(v) and v > 0)


def _leg(q, src, dst):
    _require(type(q) is dict, "missing_leg")
    _require(q.get("router") == "metis" and q.get("mode") == "ExactIn", "quote_source")
    _require(q.get("input_mint") == src and q.get("output_mint") == dst, "quote_direction")
    _require(_timestamp(q.get("at")), "quote_time")
    _require(all(_amount(q.get(k)) for k in ("input_raw", "output_raw", "minimum_raw")), "quote_quantity")
    _require(q["minimum_raw"] <= q["output_raw"], "quote_minimum")



def binding(x, digest):
    """Use after public evidence review. Return a new flat binding or raise ValueError."""
    _require(type(x) is dict and x.keys() == {"screen", "source", "venue", "missing", "receipts"}, "projection")
    try:
        canonical = json.dumps(x, sort_keys=True, ensure_ascii=True, allow_nan=False,
                               separators=(",", ":")).encode("ascii")
    except (TypeError, ValueError, RecursionError, OverflowError):
        raise ValueError("noncanonical_record") from None
    _require(type(digest) is str and sha256(canonical).hexdigest() == digest, "source_digest")
    _require(x["source"] == SOURCE and x["venue"] == "pumpswap", "public_source")
    _require(x["missing"] == {"buy": None, "sale": None}, "incomplete_pair")
    s, receipts = x["screen"], x["receipts"]
    _require(type(s) is dict and type(receipts) is dict, "binding_record")
    _require(s.get("profile") == "screen74" and s.get("dex") == x["venue"] and "fee_status" not in s, "screen")
    keys = ("mint", "pool", "quote_mint", "token_program")
    _require(all(type(s.get(k)) is str and s[k].strip() for k in keys), "identities")
    buy, sale = s.get("buy"), s.get("sale")
    _leg(buy, USDC, s["mint"])
    _leg(sale, s["mint"], USDC)
    _require(buy["input_raw"] == 500_000 and sale["input_raw"] == buy["minimum_raw"], "exact_lot")
    _require(_timestamp(s.get("at")), "screen_time")
    times = {}
    for side, leg in (("buy", buy), ("sale", sale)):
        r = receipts.get(side)
        _require(type(r) is dict and r.get("side") == side, "receipt")
        for key, value in (("source", SOURCE), ("venue", x["venue"]), ("mint", s["mint"]),
                           ("pool", s["pool"]), ("input_mint", leg["input_mint"]),
                           ("output_mint", leg["output_mint"]), ("input_raw", leg["input_raw"])):
            _require(type(r.get(key)) is type(value) and r[key] == value, "receipt_mismatch")
        _require(_timestamp(r.get("requested_at")) and r["requested_at"] == leg["at"]
                 and _timestamp(r.get("received_at")), "receipt_time")
        times[side + "_at"] = leg["at"]
        times[side + "_received_at"] = r["received_at"]
    timeline = [Decimal(str(t)) for t in (*times.values(), s["at"])]
    _require(timeline == sorted(timeline), "time_order")
    return dict(source_ref=digest, source=x["source"], venue=x["venue"],
                **{k: s[k] for k in keys}, at=s["at"], **times,
                cash_unit="micro_usdc", lot_unit="token_raw", principal=buy["input_raw"],
                lot=buy["minimum_raw"], sale_minimum=sale["minimum_raw"])
