"""Per-block concentration of the supplied settled sales."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from itertools import product


RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43",
         "r47", "r49", "r51", "r55")
CASES = tuple(product(RULES, ("kucoin", "binance"), ("0", "200")))
EDGES = ("2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01", "2026-12-01")


def dollars(value):
    return format(value, "f") if value else "0"


def describe(rows):
    totals = defaultdict(D)
    for symbol, debit, credit, _ in rows:
        totals[symbol] += credit - debit
    up = sum(v > 0 for v in totals.values())
    best = max((v for v in totals.values() if v > 0), default=D(0))
    leaders = sorted(s for s, v in totals.items() if v == best and v > 0)
    chosen = leaders[0] if leaders else ""
    retained = [net for s, _, _, net in rows if s != chosen]
    residual = sum(retained, D(0))
    if residual != sum(totals.values(), D(0)) - best:
        raise ValueError("Direct filtering and coin subtraction disagree")
    return dict(coin=chosen, coin_net=dollars(best), residual=dollars(residual),
                up_coins=up, retained_up_coins=up-int(bool(chosen)),
                retained_sales=len(retained), tie_n=len(leaders),
                coin_sales=len(rows)-len(retained),
                by_coin={s: dollars(totals[s]) for s in sorted(totals)})


def analyze(cases):
    if set(cases) != set(CASES):
        raise ValueError("Expected all 52 full account settings")
    result = {}
    with localcontext() as context:
        context.prec = 60
        for key in CASES:
            blocks = {b: [] for b in "ABCD"}
            seen = set()
            for row in cases[key]:
                stamp, symbol = row["exit"], row["symbol"]
                if not symbol or symbol != symbol.upper() or (symbol, stamp) in seen:
                    raise ValueError("Invalid symbol or duplicate sale")
                seen.add((symbol, stamp))
                dt = datetime.strptime(stamp, "%Y-%m-%dT%H:00Z")
                if dt.strftime("%Y-%m-%dT%H:00Z") != stamp or not EDGES[0] <= stamp[:10] < EDGES[-1]:
                    raise ValueError("Invalid settlement hour")
                block = "ABCD"[sum(stamp[:10] >= edge for edge in EDGES[1:-1])]
                debit, credit, net = (D(row[k]) for k in ("debit", "credit", "net"))
                if not all(v.is_finite() for v in (debit, credit, net)) or credit - debit != net:
                    raise ValueError("Incomplete or inconsistent sale")
                blocks[block].append((symbol, debit, credit, net))
            result["|".join(key)] = {b: describe(rows) for b, rows in blocks.items()}
    return result
