"""Reconcile supplied raw gains and modeled order proceeds. No repricing."""
from decimal import Decimal as D
from itertools import product


CASES = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
HOURS = (1, 4, 12, 24)
COUNTS = ("count", "gross_positive", "gross_negative", "gross_flat", "erased",
          "net_positive", "net_negative", "net_zero")
DOLLARS = ("gross", "adverse_and_rounding", "buy_commissions", "sell_commissions",
           "fixed", "cost", "net", "erased_gross", "erased_loss", "loss_from_price",
           "loss_from_costs", "total_loss", "positive_net")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def mark_values(mark):
    require(mark["exit"] and mark["reason"] in ("time", "stop"), "Missing exit")
    values = tuple(D(mark[k]) for k in ("sell", "credit", "net", "gross"))
    require(all(x.is_finite() for x in values) and values[0] > 0, "Invalid sale amounts")
    return (mark["exit"], mark["reason"], *values)


def bridge(row, extra):
    q, buy, debit = (D(row[k]) for k in ("units", "buy", "debit"))
    require(all(x.is_finite() and x > 0 for x in (q, buy, debit)), "Invalid purchase")
    principal = q * buy
    fee_in = principal / 1000
    require(debit == principal + fee_in + extra, "Wrong debit")
    require(set(row["marks"]) == set(HOURS), "Missing or extra horizon")
    stopped = None
    for h in HOURS:
        values = mark_values(row["marks"][h])
        _, reason, sell, credit, net, gross = values
        if h == 24:
            require(values == mark_values(row), "Daily endpoint changed")
        require(stopped is None or stopped == values, "Stop proceeds changed")
        if reason == "stop":
            stopped = values
        proceeds = q * sell
        fee_out = proceeds / 1000
        require(credit == proceeds - fee_out - extra and net == credit - debit, "Wrong settlement")
        adverse = gross - (proceeds - principal)
        cost = adverse + fee_in + fee_out + extra * 2
        require(adverse >= 0 and gross - cost == net, "Raw-to-net mismatch")
        erased = gross > 0 and net <= 0
        price_loss = max(-gross, D(0))
        net_loss = max(-net, D(0))
        yield h, dict(
            count=1, gross_positive=int(gross > 0), gross_negative=int(gross < 0),
            gross_flat=int(gross == 0), erased=int(erased), net_positive=int(net > 0),
            net_negative=int(net < 0), net_zero=int(net == 0),
            gross=gross, adverse_and_rounding=adverse, buy_commissions=fee_in,
            sell_commissions=fee_out, fixed=2 * extra, cost=cost, net=net,
            erased_gross=gross if erased else D(0), erased_loss=net_loss if erased else D(0),
            loss_from_price=price_loss, loss_from_costs=net_loss-price_loss,
            total_loss=net_loss, positive_net=max(net, D(0)))


def report(t):
    require(t["gross_positive"] + t["gross_flat"] + t["gross_negative"] == t["count"]
            == t["net_positive"] + t["net_zero"] + t["net_negative"], "Count mismatch")
    require(t["gross_positive"] == t["net_positive"] + t["erased"], "Sign mismatch")
    require(t["cost"] == t["adverse_and_rounding"] + t["buy_commissions"]
            + t["sell_commissions"] + t["fixed"], "Cost mismatch")
    require(t["net"] == t["gross"] - t["cost"] == t["positive_net"] - t["total_loss"],
            "Net mismatch")
    require(t["total_loss"] == t["loss_from_price"] + t["loss_from_costs"]
            and t["cost"] >= t["loss_from_costs"] >= t["erased_loss"] >= 0, "Loss mismatch")
    return {**{k: t[k] for k in COUNTS}, **{k: format(t[k], "f") for k in DOLLARS}}


def analyze(cases):
    require(set(cases) == set(CASES), "Expected eight daily cohorts")
    result = {}
    for case in CASES:
        w, feed, micro = case
        extra = D(micro) / 1000000
        totals = {h: {name: {**dict.fromkeys(COUNTS, 0), **dict.fromkeys(DOLLARS, D(0))}
                      for name in ("all", "zec", "other")} for h in HOURS}
        seen = set()
        for row in cases[case]:
            require((row["window"], row["signal"], row["execution"], row["mode"], row["micro"])
                    == (w, feed, feed, "daily", micro), "Mixed daily cohorts")
            d = row["decision"]
            require(d and d not in seen and row["symbol"], "Duplicate or missing purchase")
            seen.add(d)
            side = "zec" if row["symbol"] == "ZEC" else "other"
            for h, record in bridge(row, extra):
                for name in ("all", side):
                    for k, v in record.items():
                        totals[h][name][k] += v
        require(seen, "Empty cohort")
        output = {}
        for h, parts in totals.items():
            require(all(value == parts["zec"][k] + parts["other"][k]
                        for k, value in parts["all"].items()), "Partition mismatch")
            output[str(h)] = {name: report(t) for name, t in parts.items()}
        result["|".join(case)] = output
    return result
