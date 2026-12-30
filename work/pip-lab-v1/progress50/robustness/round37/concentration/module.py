"""Reconcile supplied costs at fixed holdings. Pre-entry movements carry no charges."""
from decimal import Decimal as D
from itertools import product

CASES = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
HOURS = (1, 4, 12, 24)
FIELDS = ("gross", "net", "cost", "buy_drag", "sell_drag", "commissions", "fixed",
          "prior_move", "delay_move", "prior_cost", "delay_cost")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def amounts(r, names):
    values = tuple(D(r[k]) for k in names)
    require(all(v.is_finite() for v in values), "Missing or invalid amount")
    return values


def decompose(row):
    c2, c1, o0, c0, o1, units, buy, debit = amounts(
        row, ("c2", "c1", "o0", "c0", "o1", "units", "buy", "debit"))
    require(min(c2, c1, o0, c0, o1, units, buy, debit) > 0, "Invalid control or purchase")
    prior = units * (c1 - c2)
    delay = units * (o1 - c1)
    require(delay == units * (o0 - c1) + units * (c0 - o0) + units * (o1 - c0),
            "Delay components do not telescope")
    extra = D(row["micro"]) / 1000000
    buy_drag = units * (buy - o1)
    fee_in = units * buy / 1000
    require(buy_drag >= units * o1 / 1000 and
            debit == units * o1 + buy_drag + fee_in + extra, "Incorrect purchase cost")
    require(set(row["marks"]) == set(HOURS), "Incomplete horizon set")
    stopped = None
    for h in HOURS:
        mark = row["marks"][h]
        require((mark["feed"], mark["micro"], mark["horizon"]) ==
                (row["signal"], row["micro"], str(h)), "Mixed mark metadata")
        require(all(mark[k] == row[k] for k in ("decision", "symbol", "entry"))
                and amounts(mark, ("units", "buy", "debit")) == (units, buy, debit),
                "Purchase identity changed")
        raw, sell, credit, net, gross = amounts(mark, ("raw_exit", "sell", "credit", "net", "gross"))
        require(raw > 0 and sell > 0 and mark["exit"] and mark["reason"] in ("stop", "time"),
                "Incomplete sale")
        settlement = (mark["exit"], mark["reason"], sell, credit, net, gross)
        if h == 24:
            require(settlement == (row["exit"], row["reason"],
                    *amounts(row, ("sell", "credit", "net", "gross"))), "Changed 24h result")
        require(stopped is None or stopped == settlement, "Sale changed after a stop")
        if mark["reason"] == "stop":
            stopped = settlement
        sell_drag = units * (raw - sell)
        fee_out = units * sell / 1000
        require(sell_drag >= units * raw / 1000 and
                credit == units * raw - sell_drag - fee_out - extra, "Incorrect sale cost")
        commissions = fee_in + fee_out
        cost = buy_drag + sell_drag + commissions + 2 * extra
        require(gross == units * (raw - o1), "Incorrect raw holding gain")
        require(net == gross - cost == credit - debit, "Net does not reconcile")
        yield h, dict(gross=gross, net=net, cost=cost, buy_drag=buy_drag, sell_drag=sell_drag,
                      commissions=commissions, fixed=2 * extra, prior_move=prior, delay_move=delay,
                      prior_cost=D(0), delay_cost=D(0))


def analyze(cases):
    require(set(cases) == set(CASES), "Expected eight daily cases")
    result = {}
    for key in CASES:
        window, feed, charge = key
        totals = {group: {str(h): dict(n=0, **dict.fromkeys(FIELDS, D(0))) for h in HOURS}
                  for group in ("all", "zec", "other")}
        decisions = set()
        for r in cases[key]:
            require((r["window"], r["signal"], r["execution"], r["mode"], r["micro"])
                    == (window, feed, feed, "daily", charge), "Mixed cohorts")
            require(r["decision"] and r["symbol"] and r["decision"] not in decisions,
                    "Missing or duplicate purchase")
            decisions.add(r["decision"])
            for h, split in decompose(r):
                for group in ("all", "zec" if r["symbol"] == "ZEC" else "other"):
                    t = totals[group][str(h)]
                    t["n"] += 1
                    for k in FIELDS:
                        t[k] += split[k]
        require(decisions, "Empty cohort")
        for h, t in totals["all"].items():
            require(all(t[k] == totals["zec"][h][k] + totals["other"][h][k] for k in t),
                    "Coin split does not reconcile")
        for group in totals.values():
            for t in group.values():
                require(t["gross"] - t["net"] == t["cost"] ==
                        t["buy_drag"] + t["sell_drag"] + t["commissions"] + t["fixed"],
                        "Aggregate cost mismatch")
                for k in FIELDS:
                    t[k] = format(t[k], "f")
        result["|".join(key)] = totals
    return result
