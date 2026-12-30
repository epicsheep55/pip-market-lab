"""PIP-391 fixed leader versus each block's own strongest profitable coin."""
from collections import defaultdict
from decimal import Decimal as D, localcontext


BOUNDARIES = ("2025-08-01", "2025-12-01", "2026-04-01", "2026-08-01", "2026-12-01")


def _winner(totals):
    return min((s for s in totals if totals[s] > 0), key=lambda s: (-totals[s], s), default="")


def _money(value):
    return format(value, "f") if value else "0"


def _ledger(rows):
    full = defaultdict(D)
    blocks = {label: defaultdict(D) for label in "ABCD"}
    for r in rows:
        coin, date = r["symbol"], r["exit"][:10]
        net = D(r["credit"]) - D(r["debit"])
        if not coin or not net.is_finite() or net != D(r["net"]):
            raise ValueError("Invalid sale identity or settlement")
        if not r["exit"].endswith("Z") or not BOUNDARIES[0] <= date < BOUNDARIES[-1]:
            raise ValueError("Settlement outside UTC history")
        label = next(b for b, end in zip("ABCD", BOUNDARIES[1:]) if date < end)
        full[coin] += net
        blocks[label][coin] += net

    leader = _winner(full)
    result = {}
    for label, totals in blocks.items():
        local = _winner(totals)
        fixed_amount = totals.get(leader, D(0))
        fixed = sum((v for s, v in totals.items() if s != leader), D(0))
        residual = sum((v for s, v in totals.items() if s != local), D(0))
        difference = fixed - residual
        if difference < 0 or difference != totals.get(local, D(0)) - fixed_amount:
            raise ValueError("Leader subtraction identity failed")
        result[label] = dict(full_coin=leader, local_coin=local,
                             fixed_residual=_money(fixed), local_residual=_money(residual),
                             difference=_money(difference), full_coin_net=_money(fixed_amount),
                             switched=int(leader != local),
                             positive_changed=int((fixed > 0) != (residual > 0)),
                             sign_changed=int(((fixed > 0) - (fixed < 0)) !=
                                              ((residual > 0) - (residual < 0))),
                             loss_addback=_money(max(D(0), -fixed_amount)))
    return result


def analyze(cases):
    with localcontext() as context:
        context.prec = 60
        return {"|".join(key): _ledger(rows) for key, rows in cases.items()}
