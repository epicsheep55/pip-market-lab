"""Audit recorded daily appointment terms, without choosing an account path."""
from decimal import Decimal as D
from itertools import product


GROUPS = tuple(product(("full", "restart"), ("kucoin", "binance")))
CHARGES = ("0", "200")
RATE = D("0.001")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def amount(value):
    return format(value, "f")


def audit(key, rows):
    extra = D(key[2]) / 1000000
    indexed = {}
    gross_sum = net_sum = buy_fees = sell_fees = adverse = D(0)
    positive = erased = 0
    for r in rows:
        d = r["decision"]
        require(d and d not in indexed and r["symbol"], "Duplicate or missing decision")
        require(all(r.get(k, v) == v for k, v in zip(("window", "feed", "micro"), key)),
                "Inconsistent case metadata")
        require(r["entry"] and r["exit"] and r["reason"] in ("time", "stop"), "Incomplete exit")
        q, buy, sell, debit, credit, net, gross = values = tuple(
            D(r[k]) for k in ("units", "buy", "sell", "debit", "credit", "net", "gross"))
        require(all(x.is_finite() for x in values) and min(q, buy, sell) > 0, "Invalid amounts")
        principal, proceeds = q * buy, q * sell
        require(D("0.42") <= principal < debit <= D("0.62"), "Principal or debit out of range")
        require(debit == principal * (1 + RATE) + extra, "Wrong purchase charge")
        require(credit == proceeds * (1 - RATE) - extra, "Wrong sale charge")
        require(net == credit - debit, "Wrong net")
        # Opposing 0.1% price shifts, with additional rounding against both orders.
        require(gross * (1 - RATE * RATE) >= proceeds * (1 + RATE) - principal * (1 - RATE),
                "Gross cannot cover the required adverse adjustments")
        drag = gross - (proceeds - principal)
        gross_sum += gross
        net_sum += net
        adverse += drag
        buy_fees += principal * RATE
        sell_fees += proceeds * RATE
        positive += gross > 0
        erased += gross > 0 and net <= 0
        signature = (q, r["exit"], r["reason"], sell)
        indexed[d] = ((r["symbol"], r["entry"], buy), signature, net)
    fixed = 2 * extra * len(indexed)
    require(gross_sum - net_sum == adverse + buy_fees + sell_fees + fixed,
            "Gross less net does not reconcile")
    return indexed, {
        "checked": len(indexed), "gross_positive": positive, "net_positive": positive - erased,
        "erased": erased, "gross": amount(gross_sum), "net": amount(net_sum),
        "gross_less_net": amount(gross_sum - net_sum), "adverse_and_rounding": amount(adverse),
        "buy_commissions": amount(buy_fees), "sell_commissions": amount(sell_fees),
        "extra_both_sides": amount(fixed),
    }


def analyze(eligible):
    require(set(eligible) == {g + (m,) for g in GROUPS for m in CHARGES},
            "Expected eight cases")
    out = {}
    for g in GROUPS:
        keys = [g + (m,) for m in CHARGES]
        (a, base), (b, extra) = [audit(k, eligible[k]) for k in keys]
        same, changed = set(), set()
        for d in a.keys() & b.keys():
            require(a[d][0] == b[d][0], "Different asset, entry or buy at the same decision")
            if a[d][1] == b[d][1]:
                require(b[d][2] - a[d][2] == D("-0.0004"), "Wrong fixed change")
                same.add(d)
            else:
                changed.add(d)
        for k, book, summary in zip(keys, (a, b), (base, extra)):
            for label, decisions in (("unchanged", same), ("changed", changed),
                                     ("only_here", book.keys() - same - changed)):
                summary[label] = len(decisions)
                summary[label + "_net"] = amount(sum((book[d][2] for d in decisions), D(0)))
            out["|".join(k)] = summary
        delta = {}
        for category in ("unchanged", "changed", "only_here"):
            col = category + "_net"
            delta[category] = D(extra[col]) - D(base[col])
        require(sum(delta.values()) == D(extra["net"]) - D(base["net"]), "Split mismatch")
        extra["delta_200_minus_0"] = {k: amount(v) for k, v in delta.items()}
    return out
