import csv
import json
from decimal import Decimal as D
from itertools import product
from pathlib import Path

from module import check


def sample(moves, leader, residual):
    accounts, sales = [], []
    feeds = ("kucoin", "binance")
    for window, signal, execution, mode, rate in product(
            ("full", "restart"), feeds, feeds, ("daily", "continuation"), ("0", "200")):
        key = dict(window=window, signal=signal, execution=execution, mode=mode, micro=rate)
        cash = D(8)
        for i, (symbol, amount) in enumerate(moves):
            cash += D(amount)
            sales.append(dict(key, symbol=symbol, debit="0.50", credit=str(D(".50") + D(amount)),
                              entry=f"2025-08-0{i+1}T01:00Z", exit=f"2025-08-0{i+1}T12:00Z",
                              net=amount, settled=str(cash)))
        accounts.append(dict(key, missing="0", unresolved="0", sales=str(len(moves)),
                             top=leader, no_asset=residual, cash=str(cash)))
    return accounts, sales


def must_fail(a, s):
    try:
        check(a, s, [])
    except ValueError:
        return
    raise AssertionError("Malformed ledger accepted")


if __name__ == "__main__":
    a, s = sample([("SOL", "-.12"), ("BTC", "0")], "", "7.88")
    assert not check(a, s, [])["passed"]
    a, s = sample([("SOL", ".03"), ("BTC", ".03")], "BTC", "8.03")
    assert check(a, s, [])["matched_coin_passes"] == 4
    a, s = sample([("SOL", ".20"), ("SOL", "-.20") , ("BTC", ".04")], "BTC", "8")
    assert check(a, s, [])["full_above_8"] == 0
    must_fail([dict(a[0], top="SOL")] + a[1:], s)
    must_fail([dict(a[0], no_asset="7.84")] + a[1:], s)
    must_fail(a, [dict(s[0], credit=".71")] + s[1:])
    must_fail(a[:-1] + [a[0]], s)
    must_fail(a, s[1:])
    must_fail(a, [dict(s[0], settled="8.21")] + s[1:])
    print("9 synthetic cases passed")
    root = Path(__file__).resolve().parents[3] / "source"
    def read(file):
        with (root / file).open(newline="", encoding="utf-8") as stream:
            return list(csv.DictReader(stream))
    result = check(read("Accounts.csv"), read("Sales.csv"), [])
    assert (result["checked"], result["sales"], result["tests"]) == (32, 3168, 4)
    assert result["matched_coin_passes"] == result["full_above_8"] == 0
    print(json.dumps(result))
