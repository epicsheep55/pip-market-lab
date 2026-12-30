"""Reconcile the final full-history settlements with the independent restart."""
from decimal import Decimal, localcontext
from itertools import product


START = "2026-08-01T00:00Z"
STOP = "2026-12-01T00:00Z"
CASES = tuple(product(("daily", "r25", "r27", "r29", "r31", "r35", "r37", "r41", "r43"),
                      ("kucoin", "binance"), ("0", "200")))
NUMERIC = ("units", "buy", "sell", "debit", "credit", "net", "gross", "cap")


def _split(rows, restart):
    carry = []
    purchases = {}
    realized = Decimal(0)
    for r in rows:
        entry, finish = r["entry"], r["exit"]
        if not entry or not finish or entry > finish or finish >= STOP or (restart and entry < START):
            raise ValueError("incomplete or out-of-window sale")
        if finish < START:
            continue
        values = {k: Decimal(r[k]) for k in NUMERIC}
        if not all(v.is_finite() for v in values.values()):
            raise ValueError("non-finite recorded terms")
        net = values["credit"] - values["debit"]
        if net != values["net"]:
            raise ValueError("inconsistent sale net")
        realized += net
        if entry < START:
            carry.append(net)
            continue
        key = r["decision"], r["symbol"], entry
        if key in purchases or not all(key):
            raise ValueError("duplicate or incomplete purchase identity")
        purchases[key] = (net, finish, r["reason"], values)
    return carry, purchases, realized


def _compare(full, reset):
    carry, d, total_d = _split(full, False)
    _, r, total_r = _split(reset, True)
    paired = d.keys() & r.keys()
    identical = {k for k in paired if d[k] == r[k]}
    changed = paired - identical
    only_d, only_r = d.keys()-paired, r.keys()-paired
    carry_net = sum(carry, Decimal(0))
    exact_net = sum((d[k][0] for k in identical), Decimal(0))
    changed_delta = sum((d[k][0] - r[k][0] for k in changed), Decimal(0))
    d_net = sum((d[k][0] for k in only_d), Decimal(0))
    r_net = sum((r[k][0] for k in only_r), Decimal(0))
    delta = carry_net + changed_delta + d_net - r_net
    if delta != total_d - total_r:
        raise ValueError("unreconciled D minus R")
    return dict(carry_n=len(carry), carry_net=str(carry_net),
                exact_n=len(identical), exact_net=str(exact_net),
                changed_n=len(changed), changed_delta=str(changed_delta),
                full_only_n=len(only_d), full_only_net=str(d_net),
                reset_only_n=len(only_r), reset_only_net=str(r_net), delta=str(delta))


def analyze(cases):
    result = {}
    with localcontext() as ctx:
        ctx.prec = 64
        for rule, feed, micro in CASES:
            full = rule, "full", feed, micro
            reset = rule, "restart", feed, micro
            if full not in cases or reset not in cases:
                raise ValueError("missing paired ledger")
            result["|".join((rule, feed, micro))] = _compare(cases[full], cases[reset])
    return result
