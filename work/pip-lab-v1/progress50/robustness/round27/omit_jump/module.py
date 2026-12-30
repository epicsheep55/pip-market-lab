"""Attribution on paired sales whose quantity or exit changed, Binance minus KuCoin."""
from decimal import Decimal as D


def _amount(value):
    if not value:
        return "0"
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _value(row, name):
    value = D(row[name])
    if not value.is_finite() or (name != "net" and value <= 0):
        raise ValueError(f"Invalid {name} in paired sale")
    return value


def _case(k, b):
    classes = ("size_only", "exit_only", "both")
    counts = dict.fromkeys(classes, 0)
    deltas = dict.fromkeys(classes, D(0))
    stopped = {"kucoin": 0, "binance": 0}
    stop_delta = D(0)
    largest = None
    for d in sorted(k.keys() & b.keys()):
        x, y = k[d], b[d]
        if (x["symbol"], x["entry"]) != (y["symbol"], y["entry"]):
            continue
        u, v = _value(x, "units"), _value(y, "units")
        resized = u != v
        reexited = (x["exit"], x["reason"]) != (y["exit"], y["reason"])
        if not (resized or reexited):
            continue
        group = "both" if resized and reexited else "size_only" if resized else "exit_only"
        change = _value(y, "net") - _value(x, "net")
        counts[group] += 1
        deltas[group] += change
        if (x["reason"] == "stop") != (y["reason"] == "stop"):
            stopped["kucoin" if x["reason"] == "stop" else "binance"] += 1
            stop_delta += change
        if largest is None or abs(change) > abs(D(largest["delta"])):
            largest = dict(decision=d, symbol=x["symbol"], group=group, delta=_amount(change),
                           kucoin_reason=x["reason"], binance_reason=y["reason"])

    result = {g: dict(count=counts[g], delta=_amount(deltas[g])) for g in classes}
    result.update(
        changed=sum(counts.values()), delta=_amount(sum(deltas.values())),
        stop_mismatch=dict(count=sum(stopped.values()), delta=_amount(stop_delta), **stopped),
        largest=largest,
    )
    return result


def analyze(cases):
    return {"|".join(key): _case(*pair) for key, pair in sorted(cases.items())}
