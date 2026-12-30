"""Attribution on completed replay paths. Never infer a missing trade."""
from decimal import Decimal as D, localcontext
from itertools import product

CELLS = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
FIELDS = ("total", "zec", "xrp", "other", "stop_delta")


def amounts(path):
    if path["halt"] or path["cash"] is None:
        return None
    totals = dict.fromkeys(("total", "zec", "xrp", "other", "stop_delta", "time"), D(0))
    seen = set()
    for r in path["sales"]:
        d, coin, reason = r["decision"], r["symbol"], r["reason"]
        if not d or d in seen or not coin or reason not in ("time", "stop"):
            raise ValueError("Missing or duplicate sale, or unknown exit type")
        seen.add(d)
        credit, debit, net = (D(r[k]) for k in ("credit", "debit", "net"))
        if not all(v.is_finite() for v in (credit, debit, net)) or credit - debit != net:
            raise ValueError("Inconsistent sale net")
        totals["total"] += net
        totals[coin.lower() if coin in ("ZEC", "XRP") else "other"] += net
        totals["stop_delta" if reason == "stop" else "time"] += net
    if D(path["cash"]) != 8 + totals["total"]:
        raise ValueError("Cash does not reconcile to all recorded sales")
    return totals


def analyze(cases, paths):
    if set(cases) != set(CELLS):
        raise ValueError("Expected eight timing cases")
    result = {}
    with localcontext() as context:
        context.prec = 60
        for key in CELLS:
            base = amounts(paths[key + ("one",)])
            if base is not None:
                original = cases[key][1]
                archived = amounts(dict(sales=original["sales"], cash=original["account"]["cash"], halt=""))
                if archived != base:
                    raise ValueError("One-hour attribution disagrees with the recorded control")
            for policy in ("odd", "even"):
                name = "|".join(key + (policy,))
                mixed = amounts(paths[key + (policy,)])
                if base is None or mixed is None:
                    result[name] = dict.fromkeys(FIELDS)
                    continue
                change = {k: mixed[k] - base[k] for k in base}
                if not (change["zec"] + change["xrp"] + change["other"]
                        == change["total"] == change["stop_delta"] + change["time"]):
                    raise ValueError("Coin or exit contributions do not reconcile")
                result[name] = {k: format(change[k], "f") if change[k] else "0" for k in FIELDS}
    return result
