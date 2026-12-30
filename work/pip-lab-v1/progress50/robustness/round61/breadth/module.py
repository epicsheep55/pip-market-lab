"""Two-source cash decomposition of the supplied settled ledgers."""
from decimal import Decimal as D, Inexact, localcontext
from itertools import product


FEEDS = ("kucoin", "binance")


def _settled(case):
    cash = D("8")
    for r in case["sales"]:
        net = D(r["credit"]) - D(r["debit"])
        if not net.is_finite() or net != D(r["net"]):
            raise ValueError("unreconciled sale")
        cash += net
        if cash != D(r["settled"]):
            raise ValueError("unreconciled settlement")
    if cash != D(case["cash"]):
        raise ValueError("unreconciled closing cash")
    return cash


def _split(kk, kb, bk, bb):
    gap = kk - bb
    ek, eb = kk - kb, bk - bb
    nk, nb = kk - bk, kb - bb
    interaction = kk - kb - bk + bb
    execution = (ek + eb) / 2
    nominations = (nk + nb) / 2
    if not (gap == ek + nb == nk + eb == execution + nominations
            and interaction == ek - eb == nk - nb):
        raise ValueError("inconsistent attribution")
    result = dict(KK=kk, KB=kb, BK=bk, BB=bb, gap=gap, execution=execution,
                  nominations=nominations, interaction=interaction,
                  execution_K=ek, execution_B=eb, nominations_K=nk, nominations_B=nb)
    return {k: format(v, "f") for k, v in result.items()}


def analyze(cases):
    result = {}
    with localcontext() as ctx:
        ctx.prec = 64
        ctx.traps[Inexact] = True
        for window, micro in sorted({(w, m) for w, _, _, m in cases}):
            order = [(window, s, e, micro) for s, e in product(FEEDS, repeat=2)]
            if any(key not in cases for key in order):
                raise ValueError("incomplete source matrix")
            # Nomination comes first, execution second: KK, KB, BK, BB.
            result[window + "|" + micro] = _split(*(_settled(cases[key]) for key in order))
    return result
