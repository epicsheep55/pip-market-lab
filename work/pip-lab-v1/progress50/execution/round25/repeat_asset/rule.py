"""Read synthetic or normalized public route evidence. No instruction decoding."""

USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
WSOL = "So11111111111111111111111111111111111111112"
PUMP = "Pump.fun Amm"
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def _address(value):
    if type(value) is not str or not 32 <= len(value) <= 44:
        return False
    n = 0
    for ch in value:
        digit = _B58.find(ch)
        if digit < 0:
            return False
        n = n * 58 + digit
    return len(value) - len(value.lstrip("1")) + (n.bit_length() + 7) // 8 == 32


def _amounts(row):
    return all(type(row.get(k)) is int and 0 < row[k] < 2**64
               for k in ("input_raw", "output_raw"))


def _side(row, buy, token, target, quote):
    if type(row) is not dict or not _amounts(row):
        return "amount"
    start, end = (USDC, token) if buy else (token, USDC)
    if (row.get("input_mint"), row.get("output_mint")) != (start, end):
        return "endpoints"
    steps = row.get("steps")
    if type(steps) is not list or not 1 <= len(steps) <= 6:
        return "steps"
    candidate = (quote, token) if buy else (token, quote)
    bridge = (USDC, WSOL) if buy else (WSOL, USDC)
    balance = {start: row["input_raw"], end: 0, WSOL: 0}
    groups = {}
    target_index = len(steps) - 1 if buy else 0
    for i, step in enumerate(steps):
        if type(step) is not dict or not _amounts(step):
            return "step_amount"
        bps = step.get("bps")
        if type(bps) is not int or not 1 <= bps <= 10000:
            return "weight"
        pool, label = step.get("pool"), step.get("label")
        if not _address(pool) or pool in balance or type(label) is not str or not label.strip():
            return "step_identity"
        src, dst = step.get("input_mint"), step.get("output_mint")
        if i == target_index:
            if (src, dst) != candidate or pool != target or label != PUMP:
                return "candidate"
        elif quote == WSOL and (src, dst) == bridge:
            if pool == target or label not in ("Raydium", "Raydium CLMM", "Raydium CP"):
                return "bridge"
        else:
            return "direction"
        debit = step["input_raw"]
        if debit > balance[src]:
            return "order"
        balance[src] -= debit
        balance[dst] += step["output_raw"]
        groups.setdefault(src, []).append((debit, bps))
    if balance != {start: 0, end: row["output_raw"], WSOL: 0}:
        return "balance"
    for parts in groups.values():
        total = sum(amount for amount, _ in parts)
        if sum(bps for _, bps in parts) != 10000:
            return "weight_total"
        if any(abs(amount * 10000 - bps * total) > (len(parts) - 1) * 10000
               for amount, bps in parts):
            return "weight_amount"
    return ""


def check(x):
    if type(x) is not dict:
        return ("route_record",)
    token, target, quote = x.get("mint"), x.get("pool"), x.get("quote_mint")
    if (not _address(token) or not _address(target) or quote not in (USDC, WSOL)
            or len({token, target, USDC, WSOL}) != 4):
        return ("route_identity",)
    errors = []
    for side in ("buy", "sale"):
        problem = _side(x.get(side), side == "buy", token, target, quote)
        if problem:
            errors.append(side + "_" + problem)
    return tuple(errors)
