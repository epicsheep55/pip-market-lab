"""Pure comparison for one pinned set of twenty public pool identities."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import json
import re

SOURCE = "53146f1618c2177ef6ce4d72057c9f3a5d7c9f3b9991dc6aa6bf6c8962c2bc49"
REVIEW = "59941413070e28450596ca0788aed687c8f6117d02c7cd6354d4df7172f631a8"
QUOTES = {"EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v": "USDC",
          "So11111111111111111111111111111111111111112": "WSOL"}
DIGITS = {c: i for i, c in enumerate("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")}
STATUSES = ("missing_pool", "wrong_chain", "wrong_base", "wrong_quote", "duplicate_pool", "exact")
LIMIT = 2_000_000


class Reject(ValueError):
    """Local failure code only."""


def require(ok, code):
    if not ok:
        raise Reject(code)


def parse(blob):
    def keys(items):
        obj = dict(items)
        require(len(items) == len(obj), "duplicate_key")
        return obj

    def integer(s):
        require(len(s) <= 64, "number")
        return int(s)

    def number(s):
        require(len(s) <= 64, "number")
        value = Decimal(s)
        require(value.is_finite() and abs(value.as_tuple().exponent) <= 90, "number")
        return value

    def invalid(_):
        raise Reject("nonfinite")

    require(type(blob) is bytes and 0 < len(blob) <= LIMIT, "size")
    try:
        return json.loads(blob.decode("utf-8"), object_pairs_hook=keys, parse_int=integer,
                          parse_float=number, parse_constant=invalid)
    except Reject:
        raise
    except (UnicodeError, ValueError, ArithmeticError, RecursionError):
        raise Reject("json") from None


def address(s):
    if type(s) is not str or not 32 <= len(s) <= 44 or s == "1" * 32:
        return False
    n = 0
    for c in s:
        if c not in DIGITS:
            return False
        n = n * 58 + DIGITS[c]
    return len(s) - len(s.lstrip("1")) + (n.bit_length() + 7) // 8 == 32


def validate(shortlist):
    require(type(shortlist) is list and len(shortlist) == 20, "sample")
    ids = set(QUOTES)
    for row in shortlist:
        require(type(row) is dict, "sample")
        for k in ("pool", "mint"):
            a = row.get(k)
            require(address(a) and a not in ids, "identity")
            ids.add(a)
        q = row.get("quote_mint")
        require(address(q) and q in QUOTES and row.get("quote") == QUOTES[q], "quote")
        for k in ("tvl", "volume_24h"):
            s = row.get(k)
            require(type(s) is str and re.fullmatch(r"[0-9]{1,16}(?:\.[0-9]{1,35})?", s)
                    and 0 < Decimal(s) <= 10**15, "reference")
    return shortlist


def get(obj, *path):
    for k in path:
        if type(obj) is not dict:
            return None
        obj = obj.get(k)
    return obj


def ppm(value, reference):
    if type(value) not in (int, Decimal) or not 0 <= value <= 10**15:
        return None
    return (Fraction(value) * 1_000_000) // Fraction(reference)


def activity(row, key):
    buys, sells = (get(row, "txns", key, side) for side in ("buys", "sells"))
    if not all(type(n) is int and 0 <= n <= 10**12 for n in (buys, sells)):
        return None
    return ("none", "buy_only", "sell_only", "both")[(buys > 0) + 2 * (sells > 0)]


def classify(rank, lead, rows, known_mints):
    pool = [r for r in rows if r.get("pairAddress") == lead["pool"]]
    chain = [r for r in pool if r.get("chainId") == "solana"]
    base = [r for r in chain if get(r, "baseToken", "address") == lead["mint"]]
    quote = [r for r in base if get(r, "quoteToken", "address") == lead["quote_mint"]]
    other = any(r.get("chainId") == "solana" and get(r, "baseToken", "address") == lead["mint"]
                and address(r.get("pairAddress")) and r["pairAddress"] != lead["pool"]
                and r["pairAddress"] not in known_mints for r in rows)
    status = "duplicate_pool" if len(pool) > 1 else next(
        (s for s, hits in zip(STATUSES, (pool, chain, base, quote)) if not hits), "exact")
    record = dict(rank=rank, pool_hits=len(pool), chain_hits=len(chain), base_hits=len(base),
                  quote_hits=len(quote), other_pool=other, status=status, raydium=None,
                  liquidity_ppm=None, volume_ppm=None, h24=None, m5=None)
    if status == "exact":
        row = quote[0]
        dex = row.get("dexId")
        record.update(raydium=(dex == "raydium") if type(dex) is str and dex else None,
                      liquidity_ppm=ppm(get(row, "liquidity", "usd"), lead["tvl"]),
                      volume_ppm=ppm(get(row, "volume", "h24"), lead["volume_24h"]),
                      h24=activity(row, "h24"), m5=activity(row, "m5"))
    return record


def tally(records):
    c = Counter(r["status"] for r in records)
    supported = unknown = 0
    for r in records:
        if r["status"] != "exact":
            continue
        if None in (r["liquidity_ppm"], r["volume_ppm"], r["h24"]):
            unknown += 1
        elif r["liquidity_ppm"] >= 500000 and r["volume_ppm"] >= 1 and r["h24"] == "both":
            supported += 1
    return {**{s: c[s] for s in STATUSES},
            "other_pool": sum(r["other_pool"] for r in records),
            "label_agrees": sum(r["raydium"] is True for r in records),
            "liquidity_known": sum(r["liquidity_ppm"] is not None for r in records),
            "volume_known": sum(r["volume_ppm"] is not None for r in records),
            "liquidity_half": sum((r["liquidity_ppm"] or 0) >= 500000 for r in records),
            "volume_positive_ppm": sum((r["volume_ppm"] or 0) >= 1 for r in records),
            "both_h24": sum(r["h24"] == "both" for r in records),
            "both_m5": sum(r["m5"] == "both" for r in records),
            "supported": supported, "support_unknown": unknown}


def compare(shortlist, rows):
    validate(shortlist)
    require(type(rows) is list and len(rows) <= 2000 and
            all(type(r) is dict for r in rows), "shape")
    require(not rows or any(address(r.get("pairAddress")) for r in rows), "shape")
    known_mints = set(QUOTES) | {r["mint"] for r in shortlist}
    records = [classify(rank, lead, rows, known_mints) for rank, lead in enumerate(shortlist, 1)]
    return {"rows": len(rows), "leads": records, "counts": tally(records)}
