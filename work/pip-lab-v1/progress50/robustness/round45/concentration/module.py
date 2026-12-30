"""Count and omit signed ZEC contributions by the UTC date of purchase."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from itertools import product


RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
FULL = tuple(product(RULES, ("full",), ("kucoin", "binance"), ("0", "200")))


def dollars(value):
    return format(value, "f") if value else "0"


def account(rows):
    days = defaultdict(D)
    n = zec_n = winners = 0
    cash = D(8)
    zec = other = D(0)
    seen = set()
    for r in rows:
        stamp = r["entry"]
        dt = datetime.strptime(stamp, "%Y-%m-%dT%H:00Z")
        if (dt.strftime("%Y-%m-%dT%H:00Z") != stamp or
                not "2025-08-01" <= stamp[:10] < "2026-12-01"):
            raise ValueError("Invalid UTC purchase hour")
        symbol = r["symbol"]
        if not symbol or symbol != symbol.upper() or (symbol, stamp) in seen:
            raise ValueError("Missing symbol or duplicate purchase")
        seen.add((symbol, stamp))
        credit, debit, net = (D(r[k]) for k in ("credit", "debit", "net"))
        if not all(v.is_finite() for v in (credit, debit, net)) or credit - debit != net:
            raise ValueError("Unreconciled sale")
        cash += net
        if "settled" in r and D(r["settled"]) != cash:
            raise ValueError("Settlement balance mismatch")
        n += 1
        if symbol == "ZEC":
            days[stamp[:10]] += net
            zec += net
            zec_n += 1
            winners += net > 0
        else:
            other += net
    if sum(days.values(), D(0)) != zec or cash != 8 + zec + other:
        raise ValueError("Account attribution mismatch")
    ranked = sorted(((d, v) for d, v in days.items() if v > 0), key=lambda t: (-t[1], t[0]))
    day, best = ranked[0] if ranked else ("", D(0))
    retained = 8 + other + sum((v for d, v in days.items() if d != day), D(0))
    if retained != cash - best or cash - zec != 8 + other:
        raise ValueError("Omissions failed to reconcile")
    return dict(n=n, cash=dollars(cash), zec=dollars(zec), other=dollars(other),
                zec_n=zec_n, zec_winners=winners, zec_days=len(days), positive_days=len(ranked),
                strongest_date=day, strongest_net=dollars(best), cash_without_date=dollars(retained),
                cash_without_zec=dollars(cash-zec),
                top3_positive=[dict(date=d, net=dollars(v)) for d, v in ranked[:3]])


def analyze(cases):
    if {k for k in cases if k[1] == "full"} != set(FULL):
        raise ValueError("Expected 36 full accounts")
    with localcontext() as context:
        context.prec = 60
        return {"|".join(k): account(cases[k]) for k in FULL}
