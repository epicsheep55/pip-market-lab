from itertools import product
from module import check


def trial(trades, cash, no_best):
    accounts, sales = [], []
    keys = product(("full", "restart"), ("kucoin", "binance"), ("kucoin", "binance"),
                   ("daily", "continuation"), ("0", "200"))
    for w, s, e, m, c in keys:
        k = dict(window=w, signal=s, execution=e, mode=m, micro=c)
        accounts.append(dict(**k, sales=str(len(trades)), missing="0", unresolved="0",
                             cash=cash, no_best=no_best))
        for day, symbol, debit, credit, net in trades:
            sales.append(dict(**k, decision=f"2025-09-0{day}T00:00Z", symbol=symbol,
                              exit=f"2025-09-0{day}T04:00Z", debit=debit, credit=credit, net=net))
    result = check(accounts, sales, None)
    assert result["checked"] == 32
    return result


loss = (1, "ETH", ".52", ".50", "-.02")
first = (1, "BTC", ".43", ".48", ".05")
second = (2, "ZEC", ".55", ".60", ".05")
larger_credit = (3, "SOL", ".61", ".63", ".02")

neg = trial([loss], "7.98", "7.98")
assert not neg["passed"] and all(p["kucoin"] is None for p in neg["pairs"].values())
tied = trial([second, first], "8.10", "8.05")
assert tied["passed"] and all(p["kucoin"]["symbol"] == "BTC" for p in tied["pairs"].values())
rank = trial([larger_credit, first], "8.07", "8.02")
assert rank["passed"] and all(p["binance"]["symbol"] == "BTC" for p in rank["pairs"].values())
assert not trial([first], "8.05", "8.00")["passed"]
try:
    trial([first], "8.05", "8.01")
except ValueError as error:
    assert error.args[0][0] == "cash mismatch"
else:
    raise AssertionError("accepted incorrect deletion cash")
print("5 synthetic checks passed")
