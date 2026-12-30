"""Nominee concentration in whole accounts and their best settlement month."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from itertools import product


CASES = tuple(product(("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41"),
                      ("full", "restart"), ("kucoin", "binance"), ("0", "200")))
MONTHS = tuple(f"{year}-{month:02d}" for year, months in
               ((2025, range(8, 13)), (2026, range(1, 12))) for month in months)


def strongest(values):
    """Only positive totals qualify. Sorted keys settle ties deterministically."""
    label, amount = "", D(0)
    for key in sorted(values):
        if values[key] > amount:
            label, amount = key, values[key]
    return label, amount


def one(key, rows):
    months = MONTHS if key[1] == "full" else MONTHS[-4:]
    monthly = {m: defaultdict(D) for m in months}
    coins = defaultdict(D)
    credits = debits = D(0)
    for r in rows:
        stamp = r["exit"]
        month = stamp[:7]
        symbol = r["symbol"]
        if (not symbol or symbol != symbol.upper() or month not in monthly or
                datetime.strptime(stamp, "%Y-%m-%dT%H:00Z").strftime("%Y-%m-%dT%H:00Z") != stamp):
            raise ValueError("Invalid symbol or settlement time")
        debit, credit, net = (D(r[k]) for k in ("debit", "credit", "net"))
        if not all(v.is_finite() for v in (debit, credit, net)) or credit - debit != net:
            raise ValueError("Missing or inconsistent settlement")
        coins[symbol] += net
        monthly[month][symbol] += net
        credits += credit
        debits += debit

    by_month = {m: sum(values.values(), D(0)) for m, values in monthly.items()}
    total = credits - debits
    if total != sum(by_month.values(), D(0)) or total != sum(coins.values(), D(0)):
        raise ValueError("Account totals failed to reconcile")
    best_month, best = strongest(by_month)
    chosen = monthly.get(best_month, {})
    account_top, account_top_net = strongest(coins)
    month_top, month_top_net = strongest(chosen)
    zec, best_zec = coins.get("ZEC", D(0)), chosen.get("ZEC", D(0))
    if bool(month_top) != bool(best_month):
        raise ValueError("Positive month without a positive constituent")
    result = dict(best_month=best_month, month_top=month_top, account_top=account_top)
    dollars = dict(net=total, zec=zec, other=total-zec, best_month_net=best,
                   best_zec=best_zec, best_other=best-best_zec,
                   account_top_net=account_top_net, month_top_net=month_top_net,
                   month_top_account_net=coins.get(month_top, D(0)),
                   account_top_month_net=chosen.get(account_top, D(0)),
                   net_less_best_month=total-best, net_less_month_top=total-month_top_net)
    result.update({k: format(v, "f") if v else "0" for k, v in dollars.items()})
    return result


def analyze(cases):
    if set(cases) != set(CASES):
        raise ValueError("Expected 64 supplied case ledgers")
    with localcontext() as context:
        context.prec = 60
        return {"|".join(k): one(k, cases[k]) for k in CASES}
