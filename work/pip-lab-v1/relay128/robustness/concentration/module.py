"""Identify contributors to a supplied 168-hour settlement interval."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, localcontext


def dollars(x):
    return format(x, "f") if x else "0"


def stamp(value):
    instant = datetime.strptime(value, "%Y-%m-%dT%H:00Z")
    if instant.strftime("%Y-%m-%dT%H:00Z") != value:
        raise ValueError("Invalid UTC settlement hour")
    return instant


def describe(case, best):
    start, end = stamp(best["start"]), stamp(best["end"])
    if end - start != timedelta(hours=168):
        raise ValueError("Expected seven full UTC days")
    inside, seen = [], set()
    cash = D(8)
    for sale in case["sales"]:
        exit_time = stamp(sale["exit"])
        symbol = sale["symbol"]
        identity = (sale["exit"], symbol, sale["entry"])
        if not symbol or identity in seen:
            raise ValueError("Missing symbol or duplicate sale")
        seen.add(identity)
        debit, credit, net = (D(sale[field]) for field in ("debit", "credit", "net"))
        if not all(x.is_finite() for x in (credit, debit, net)) or credit - debit != net:
            raise ValueError("Unreconciled settlement")
        cash += credit - debit
        if start <= exit_time < end:
            inside.append((sale["exit"], symbol, sale["entry"], net))
    if cash != D(case["cash"]):
        raise ValueError("Closing cash does not match recorded sales")
    inside.sort()
    totals = defaultdict(D)
    counts, wins = Counter(), Counter()
    for _, symbol, _, net in inside:
        totals[symbol] += net
        counts[symbol] += 1
        wins[symbol] += net > 0
    total = sum(totals.values(), D(0))
    if total != D(best["net"]) or len(inside) != int(best["count"]):
        raise ValueError("Interval totals do not match the supplied maximum")
    top = min((s for s in totals if totals[s] > 0), key=lambda s: (-totals[s], s), default="")
    top_net = totals.get(top, D(0))
    positive = [i for i, row in enumerate(inside) if row[3] > 0]
    negative = [i for i, row in enumerate(inside) if row[3] < 0]
    winner = max(positive, key=lambda i: inside[i][3], default=None)
    loser = min(negative, key=lambda i: inside[i][3], default=None)
    empty = ("", "", "", D(0))
    high = inside[winner] if winner is not None else empty
    low = inside[loser] if loser is not None else empty
    remaining = dict.fromkeys(totals, D(0))
    for i, (_, symbol, _, net) in enumerate(inside):
        if i != winner:
            remaining[symbol] += net
    less_best = sum(remaining.values(), D(0))
    other = sum((net for _, s, _, net in inside if s != top), D(0))
    if less_best != total - high[3] or other != total - top_net:
        raise ValueError("Contributor omission mismatch")
    return dict(
        n=len(inside), net=dollars(total), wins=len(positive), losses=len(negative),
        flats=len(inside)-len(positive)-len(negative), exit_dates=len({r[0][:10] for r in inside}),
        by_coin={s: dollars(totals[s]) for s in sorted(totals)},
        coin_sales={s: counts[s] for s in sorted(totals)},
        coin_wins={s: wins[s] for s in sorted(totals)},
        top_coin=top, top_coin_net=dollars(top_net), less_coin=dollars(other),
        best_sale=dollars(high[3]), best_symbol=high[1], best_exit=high[0], best_entry=high[2],
        best_ties=sum(inside[i][3] == high[3] for i in positive),
        largest_loss=dollars(low[3]), loss_symbol=low[1], loss_exit=low[0], loss_entry=low[2],
        less_best=dollars(less_best), positive_without_best=less_best > 0,
        remaining_by_coin={s: dollars(remaining[s]) for s in sorted(remaining)})


def analyze(cases, best):
    if not cases or set(cases) != set(best):
        raise ValueError("Cases differ from selected intervals")
    with localcontext() as ctx:
        ctx.prec = 60
        return {"|".join(k): describe(cases[k], best[k]) for k in sorted(cases)}
