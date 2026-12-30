"""Exact integer amounts on an anonymous USDC purchase and immediate reverse quote."""

USDC = "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v"
MAX = (1 << 64) - 1


def _raw(n):
    return type(n) is int and 1 <= n <= MAX


def check(x):
    if type(x) is not dict:
        return ("amount_shape",)
    buy, sale = x.get("buy"), x.get("sale")
    if type(buy) is not dict or type(sale) is not dict:
        return ("amount_missing",)
    for leg in (buy, sale):
        if type(leg.get("mode")) is not str or leg["mode"] != "ExactIn":
            return ("amount_mode",)
        if not all(_raw(leg.get(k)) for k in ("input_raw", "output_raw", "minimum_raw")):
            return ("amount_range",)
        if leg["minimum_raw"] > leg["output_raw"]:
            return ("amount_minimum",)
        steps = leg.get("steps")
        if type(steps) is not list or not steps:
            return ("amount_steps",)
        for step in steps:
            if type(step) is not dict or not _raw(step.get("input_raw")) or not _raw(step.get("output_raw")):
                return ("amount_step_range",)
    for mint in (buy.get("input_mint"), sale.get("output_mint")):
        if type(mint) is not str or mint != USDC:
            return ("amount_usdc",)
    if buy["input_raw"] != 500_000:
        return ("amount_principal",)
    if sale["input_raw"] != buy["minimum_raw"]:
        return ("amount_reverse",)
    return ()
