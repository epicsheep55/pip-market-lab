"""Reconcile recorded cash differences without changing any trades."""
from decimal import Decimal as D, InvalidOperation
from itertools import product


PAIRS = tuple(product(("full", "restart"), ("kucoin", "binance"),
                      ("daily", "continuation")))
FEES = ("0", "200")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def matched(rows):
    for r in rows:
        if r["signal"] != r["execution"]:
            continue
        pair = r["window"], r["signal"], r["mode"]
        require(pair in PAIRS and r["micro"] in FEES, "unknown account or charge")
        yield (pair, r["micro"]), r


def dollar(x):
    return format(x, "f")


def check(accounts, sales, reviews):
    results = []
    try:
        balances, books, plans = {}, {}, {}
        for key, r in matched(accounts):
            require(key not in balances, "duplicate account")
            require(r["missing"] == r["unresolved"] == "0", "incomplete account")
            balances[key] = (int(r["sales"]), D(r["cash"]))
            books[key], plans[key] = {}, {}
        require(set(balances) == set(product(PAIRS, FEES)), "missing account or charge")
        for key, r in matched(reviews):
            d = r["decision"]
            require(d and d not in plans[key], "duplicate or blank review decision")
            plans[key][d] = (r["symbol"], r["status"])
        for key, r in matched(sales):
            d, sym = r["decision"], r["symbol"]
            require(sym and (d, sym) not in books[key], "duplicate or blank sale")
            require(plans[key].get(d) == (sym, "bought"), "sale mismatches review")
            charge = D(key[1]) / 1000000
            units, buy, sell = map(D, (r["units"], r["buy"], r["sell"]))
            debit, credit, net = map(D, (r["debit"], r["credit"], r["net"]))
            require(units > 0 and buy > 0 and sell > 0 and
                    debit == units * buy * D("1.001") + charge and
                    credit == units * sell * D("0.999") - charge and
                    credit - debit == net, "sale amount or charge mismatch")
            books[key][d, sym] = (units, (r["entry"], buy),
                                  (r["exit"], sell, r["reason"], int(r["extended"])), net)
        for key, book in books.items():
            bought = {(d, s) for d, (s, status) in plans[key].items() if status == "bought"}
            require(plans[key] and bought == book.keys(), "missing sales or reviews")
            require((len(book), 8 + sum(t[3] for t in book.values())) == balances[key],
                    "sales count or cash mismatch")
        for pair in PAIRS:
            k0, k1 = (pair, "0"), (pair, "200")
            a, b = books[k0], books[k1]
            require(plans[k0].keys() == plans[k1].keys() and
                    all(v[0] == plans[k1][d][0] for d, v in plans[k0].items()),
                    "review choices differ")
            counts = dict.fromkeys(("same", "size", "exit", "both"), 0)
            effects = dict.fromkeys(counts, D(0))
            for event in a.keys() & b.keys():
                left, right = a[event], b[event]
                require(left[1] == right[1], "matched purchase changed time or price")
                size, exit_change = left[0] != right[0], left[2] != right[2]
                label = ("same", "size", "exit", "both")[size + 2 * exit_change]
                counts[label] += 1
                effects[label] += right[3] - left[3]
            require(effects["same"] == D("-0.0004") * counts["same"],
                    "identical execution charge mismatch")
            for label, left, right in (("only0", a, b), ("only200", b, a)):
                unique = left.keys() - right.keys()
                counts[label] = len(unique)
                effects[label] = sum((left[x][3] for x in unique), D(0))
            delta = balances[k1][1] - balances[k0][1]
            require(sum(effects[t] for t in ("same", "size", "exit", "both"))
                    + effects["only200"] - effects["only0"] == delta, "delta mismatch")
            results.append(dict(pair="/".join(pair), counts=counts,
                                dollars={k: dollar(v) for k, v in effects.items()},
                                delta=dollar(delta)))
    except (KeyError, TypeError, ValueError, InvalidOperation) as err:
        return dict(passed=False, checked=len(results), error=str(err))
    return dict(passed=True, checked=len(results), pairs=results)
