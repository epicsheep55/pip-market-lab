"""Strict paired ledger comparison; all dollar differences are Binance minus KuCoin."""
from decimal import Decimal as D


def _leg(row):
    debit, credit, net = (D(row[k]) for k in ("debit", "credit", "net"))
    if not all(v.is_finite() for v in (debit, credit, net)) or credit - debit != net:
        raise ValueError("invalid recorded net in a strict pair")
    return debit, credit, net


def _compare(kucoin, binance):
    identity = ("decision", "symbol", "entry", "exit", "reason")
    positive = negative = tied = to_gain = to_loss = 0
    k_net = b_net = floor = credit_delta = debit_delta = D(0)
    increases = decreases = D(0)
    for decision in sorted(kucoin.keys() & binance.keys()):
        k, b = kucoin[decision], binance[decision]
        if k["decision"] != decision or b["decision"] != decision:
            raise ValueError("sale keyed by an inconsistent decision")
        if any(k[f] != b[f] for f in identity) or D(k["units"]) != D(b["units"]):
            continue
        kd, kc, kn = _leg(k)
        bd, bc, bn = _leg(b)
        diff = bn - kn
        credit_delta += bc - kc
        debit_delta += bd - kd
        k_net += kn
        b_net += bn
        floor += min(kn, bn)
        positive += diff > 0
        negative += diff < 0
        tied += diff == 0
        to_gain += kn < 0 < bn
        to_loss += bn < 0 < kn
        increases += max(diff, D(0))
        decreases += min(diff, D(0))
    delta = b_net - k_net
    if not (delta == credit_delta - debit_delta == increases + decreases
            and floor == k_net + decreases == b_net - increases):
        raise ValueError("strict ledger decomposition failed")
    return dict(strict=positive + negative + tied, floor=str(floor), delta=str(delta),
                credit_delta=str(credit_delta), debit_delta=str(debit_delta),
                buy_contribution=str(-debit_delta), kucoin_net=str(k_net), binance_net=str(b_net),
                positive=positive, negative=negative, tied=tied, positive_delta=str(increases),
                negative_delta=str(decreases), reversals=to_gain + to_loss,
                loss_to_gain=to_gain, gain_to_loss=to_loss, reconciled=True)


def analyze(cases):
    return {"|".join(key): _compare(*pair) for key, pair in sorted(cases.items())}
