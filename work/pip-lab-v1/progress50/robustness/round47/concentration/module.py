"""Apply the single strongest full-history coin to all four blocks and restart."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext
from itertools import product

RULES = ("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43")
GROUPS = tuple(product(RULES, ("kucoin", "binance"), ("0", "200")))
STARTS = ("2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01", "2026-12-01")


def dollars(value):
    return format(value, "f") if value else "0"


def settled(rows, restart=False):
    seen = set()
    for row in rows:
        stamp, symbol = row["exit"], row["symbol"]
        if not symbol or symbol != symbol.upper() or (stamp, symbol) in seen:
            raise ValueError("Missing coin or duplicate settlement")
        seen.add((stamp, symbol))
        date = datetime.strptime(stamp, "%Y-%m-%dT%H:00Z")
        if (date.strftime("%Y-%m-%dT%H:00Z") != stamp or
                not STARTS[3 if restart else 0] <= stamp[:10] < STARTS[-1]):
            raise ValueError("Invalid exit time")
        credit, debit, net = (D(row[k]) for k in ("credit", "debit", "net"))
        if not all(x.is_finite() for x in (credit, debit, net)) or credit - debit != net:
            raise ValueError("Incomplete or inconsistent sale")
        block = "R" if restart else "ABCD"[sum(stamp[:10] >= x for x in STARTS[1:4])]
        yield block, symbol, net, stamp[:10]


def account(full, restart):
    by_coin = defaultdict(D)
    blocks = {name: [] for name in "ABCDR"}
    for name, symbol, net, day in settled(full):
        by_coin[symbol] += net
        blocks[name].append((symbol, net, day))
    top = min((s for s in by_coin if by_coin[s] > 0),
              key=lambda s: (-by_coin[s], s), default="")
    amount = by_coin.get(top, D(0))
    total = sum(by_coin.values(), D(0))
    for name, symbol, net, day in settled(restart, True):
        blocks[name].append((symbol, net, day))
    out = {}
    signs = []
    for name, sales in blocks.items():
        chosen = [(net, day) for s, net, day in sales if s == top]
        top_net = sum((net for net, _ in chosen), D(0))
        other = sum((net for s, net, _ in sales if s != top), D(0))
        net = sum((v for _, v, _ in sales), D(0))
        if net != top_net + other:
            raise ValueError("Block totals do not reconcile")
        out[name] = dict(n=len(sales), top_n=len(chosen), top_days=len({d for _, d in chosen}),
                         net=dollars(net), top_net=dollars(top_net), no_coin=dollars(other))
        if name != "R":
            signs.append((net > 0, top_net > 0, other > 0))
    for field, expected in (("net", total), ("top_net", amount), ("no_coin", total-amount)):
        if sum(D(out[b][field]) for b in "ABCD") != expected:
            raise ValueError("Full-history contribution mismatch")
    return dict(top=top, amount=dollars(amount), net=dollars(total), no_coin=dollars(total-amount),
                blocks=out, positive_blocks=sum(s[0] for s in signs),
                top_positive_blocks=sum(s[1] for s in signs),
                no_coin_positive_blocks=sum(s[2] for s in signs),
                surviving_blocks=sum(s[0] and s[2] for s in signs),
                lost_blocks=sum(s[0] and not s[2] for s in signs),
                gained_blocks=sum(not s[0] and s[2] for s in signs))


def analyze(cases):
    if set(cases) != {(r, w, f, m) for r, f, m in GROUPS for w in ("full", "restart")}:
        raise ValueError("Expected all 72 supplied ledgers")
    with localcontext() as ctx:
        ctx.prec = 60
        return {"|".join((r, f, m)): account(cases[r, "full", f, m], cases[r, "restart", f, m])
                for r, f, m in GROUPS}
