"""Necessary venue restrictions for the public projection, independent of quote quality."""
_CASH = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
_WRAPPED = "So11111111111111111111111111111111111111112"
_SPL = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
_SPL22 = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
_PUMP = "Pump.fun Amm"
_LABELS = ("Raydium", "Raydium CLMM", "Raydium CP", _PUMP)


def _side(quote, buy, mint, restricted):
    if type(quote) is not dict:
        return "venue_missing"
    steps = quote.get("steps")
    if type(steps) is not list or not 1 <= len(steps) <= 6:
        return "venue_steps"
    candidate_count = 0
    for step in steps:
        if type(step) is not dict:
            return "venue_step"
        label = step.get("label")
        if type(label) is not str or label not in _LABELS:
            return "venue_label"
        src, dst = step.get("input_mint"), step.get("output_mint")
        if type(src) is not str or type(dst) is not str:
            return "venue_mints"
        # Orient both sides as cash -> [wrapped SOL] -> candidate.
        a, b = (src, dst) if buy else (dst, src)
        if (a, b) == (_CASH, _WRAPPED):
            if label == _PUMP:
                return "venue_bridge"
        elif a in (_CASH, _WRAPPED) and b == mint:
            candidate_count += 1
            if restricted and label != _PUMP:
                return "venue_token22"
        else:
            return "venue_hop"
    if not candidate_count:
        return "venue_candidate"
    if restricted and candidate_count != 1:
        return "venue_token22"
    return ""


def check(x):
    if type(x) is not dict:
        return ("venue_shape",)
    mint, program = x.get("mint"), x.get("token_program")
    if type(mint) is not str or not mint.strip() or mint in (_CASH, _WRAPPED):
        return ("venue_mint",)
    if type(program) is not str or program not in (_SPL, _SPL22):
        return ("venue_program",)
    errors = []
    for side in ("buy", "sale"):
        reason = _side(x.get(side), side == "buy", mint, program == _SPL22)
        if reason:
            errors.append(side + "_" + reason)
    return tuple(errors)
