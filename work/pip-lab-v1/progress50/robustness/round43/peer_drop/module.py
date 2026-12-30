"""Compare exit and entry UTC month labels on the same settled trades."""
from collections import defaultdict
from datetime import datetime
from decimal import Decimal as D, localcontext


def _stamp(text):
    stamp = datetime.fromisoformat(text)
    if stamp.strftime("%Y-%m-%dT%H:00Z") != text or stamp.minute:
        raise ValueError("Expected a UTC whole-hour timestamp")
    return stamp


def _omit(totals, net):
    best = max([D(0), *totals.values()])
    month = min((m for m, value in totals.items() if value == best and best > 0), default="")
    return month, net - best


def _case(window, rows):
    start = {"full": "2025-08", "restart": "2026-08"}[window]
    entries, exits = defaultdict(D), defaultdict(D)
    net = moved = D(0)
    moves = []
    for row in rows:
        opened, closed = _stamp(row["entry"]), _stamp(row["exit"])
        entry, exit_month = row["entry"][:7], row["exit"][:7]
        if closed < opened or not start <= entry <= exit_month <= "2026-11":
            raise ValueError("Invalid holding dates")
        amount = D(row["credit"]) - D(row["debit"])
        if not amount.is_finite() or amount != D(row["net"]):
            raise ValueError("Invalid settlement amount")
        entries[entry] += amount
        exits[exit_month] += amount
        net += amount
        if entry != exit_month:
            moved += amount
            moves.append({"entry": row["entry"], "exit": row["exit"],
                          "symbol": row["symbol"], "net": format(amount, "f")})
    if sum(entries.values()) != net or sum(exits.values()) != net:
        raise ValueError("Relabeling changed the original total")
    em, er = _omit(exits, net)
    am, ar = _omit(entries, net)
    return {"cross_month": len(moves), "moved_net": format(moved, "f"),
            "exit_month": em, "entry_month": am,
            "exit_remaining": format(er, "f"), "entry_remaining": format(ar, "f"),
            "sign_change": (er > 0) != (ar > 0), "month_change": em != am, "moves": moves}


def analyze(cases):
    with localcontext() as context:
        context.prec = 60
        return {"|".join(key): _case(key[1], rows) for key, rows in cases.items()}
