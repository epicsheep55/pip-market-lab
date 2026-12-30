"""Offline checks on the public source declarations and returned venue paths."""
USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WSOL = "So11111111111111111111111111111111111111112"
ORDER = "https://api.jup.ag/swap/v2/order"
BRIDGES = ("Raydium", "Raydium CLMM", "Raydium CP")
TARGET = "Pump.fun Amm"
_SIDES = ("buy", "sale")
_RECEIPT = frozenset(("side", "source", "venue", "mint", "pool", "input_mint",
                      "output_mint", "input_raw", "requested_bps", "error_free",
                      "public_only", "requested_at", "received_at"))


def _same(got, expected):
    return type(got) is type(expected) and got == expected


def _route(leg, buy, mint, quote, pool):
    if type(leg) is not dict:
        return "missing"
    if not _same(leg.get("mode"), "ExactIn") or not _same(leg.get("router"), "metis"):
        return "router"
    src, dst = (USDC, mint) if buy else (mint, USDC)
    if not _same(leg.get("input_mint"), src) or not _same(leg.get("output_mint"), dst):
        return "direction"
    steps = leg.get("steps")
    if type(steps) is not list or not 1 <= len(steps) <= 6:
        return "steps"
    if (len(steps) == 1) != (quote == USDC):
        return "path"
    # Reverse the sale order for traversal only. Each edge keeps its real direction.
    ordered = steps if buy else steps[::-1]
    for i, step in enumerate(ordered):
        if type(step) is not dict:
            return "step"
        candidate = i == len(ordered)-1
        a, b = (quote, mint) if candidate else (USDC, WSOL)
        if not buy:
            a, b = b, a
        if not _same(step.get("input_mint"), a) or not _same(step.get("output_mint"), b):
            return "edge"
        label, key = step.get("label"), step.get("pool")
        if candidate:
            if not _same(label, TARGET) or not _same(key, pool) or not _same(step.get("bps"), 10000):
                return "target"
        elif (type(label) is not str or label not in BRIDGES or type(key) is not str
              or not key.strip() or key in (mint, pool, USDC, WSOL)):
            return "bridge"
    return ""


def _side(screen, receipts, side):
    receipt, leg = receipts[side], screen.get(side)
    if type(receipt) is not dict or receipt.keys() != _RECEIPT:
        return "receipt"
    if not _same(receipt["side"], side):
        return "side"
    if not _same(receipt["source"], ORDER) or not _same(receipt["venue"], "pumpswap"):
        return "source"
    if not _same(receipt["requested_bps"], 74):
        return "request"
    if receipt["error_free"] is not True or receipt["public_only"] is not True:
        return "declaration"
    if any(not _same(receipt[k], screen[k]) for k in ("mint", "pool")):
        return "identity"
    issue = _route(leg, side == "buy", screen["mint"], screen["quote_mint"], screen["pool"])
    if issue:
        return issue
    if type(leg.get("input_raw")) is not int or not 1 <= leg["input_raw"] < 2**64:
        return "amount"
    if any(not _same(receipt[k], leg[k]) for k in ("input_mint", "output_mint", "input_raw")):
        return "binding"
    return ""


def check(x):
    if type(x) is not dict or not _same(x.get("source"), ORDER):
        return ("public_source",)
    if not _same(x.get("venue"), "pumpswap"):
        return ("public_venue",)
    screen, receipts = x.get("screen"), x.get("receipts")
    if (type(screen) is not dict or "fee_status" in screen or
            not _same(screen.get("profile"), "screen74") or
            not _same(screen.get("dex"), "pumpswap")):
        return ("public_profile",)
    if type(receipts) is not dict or receipts.keys() != set(_SIDES):
        return ("public_receipts",)
    if (any(type(screen.get(k)) is not str or not screen[k].strip()
            for k in ("mint", "pool", "quote_mint")) or
            screen["quote_mint"] not in (USDC, WSOL) or
            len({screen["mint"], screen["pool"], USDC, WSOL}) != 4):
        return ("public_identity",)
    errors = []
    for side in _SIDES:
        issue = _side(screen, receipts, side)
        if issue:
            errors.append(side + "_public_" + issue)
    return tuple(errors)
