"""Synthetic ledger exercises. Python 3.12 -B -I -S."""
from copy import deepcopy
from decimal import Decimal as D
from itertools import product
from json import dumps
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import module


def sample(micro):
    fee = D(micro) / 1000000
    # Raw entry is $1. Timed raw sale is $1.10. A separate stop gaps to $0.80.
    q = D(".6187") if micro == "0" else D(".6185")
    cash, sales, reviews = D("8"), [], []
    for day, reason, sell, move in [(1, "time", "1.09890", ".10"), (5, "stop", ".79920", "-.20")]:
        today = f"2026-08-0{day}"
        decision = today + "T00:00Z"
        entry = today + "T01:00Z"
        exit_time = "2026-08-04T01:00Z" if reason == "time" else entry
        debit = q * D("1.002001") + fee
        credit = q * D(sell) * D(".999") - fee
        cash += credit - debit
        reviews.append(dict(symbol="XRP", decision=decision, status="bought"))
        sales.append(dict(symbol="XRP", decision=decision, entry=entry, exit=exit_time, reason=reason,
                          units=str(q), buy="1.001", sell=sell, debit=str(debit), credit=str(credit),
                          net=str(credit - debit), gross=str(q * D(move)), settled=str(cash), cap=".62"))
    return dict(reviews=reviews, sales=sales, cash=str(cash))


keys = product(("full", "restart"), ("kucoin", "binance"), ("kucoin", "binance"), ("0", "200"))
cases = {key: sample(key[-1]) for key in keys}
out = module.analyze(cases)
dumps(out, allow_nan=False)
for key, case in cases.items():
    result = out["|".join(key)]
    assert result["sales"] == 2
    assert D(result["cash"]) == D(case["cash"])
    assert D(result["min_free"]) == 8 - D(case["sales"][0]["debit"])
    assert D(result["net"]) == D(result["gross"]) - D(result["cost"]) == D(case["cash"]) - 8

key = ("full", "kucoin", "binance", "0")
for field, bad in (("units", ".61871"), ("units", ".6186"), ("buy", "1.001001"),
                   ("sell", "1.098901"), ("debit", ".62"), ("credit", ".6"),
                   ("gross", ".12"), ("settled", "9"), ("cap", ".63"), ("reason", "stop")):
    invalid = deepcopy(cases[key])
    invalid["sales"][0][field] = bad
    try:
        module.analyze({key: invalid})
    except ValueError:
        continue
    raise AssertionError(field)
rules = module._rules()
rules["XRP"]["min_funds"] = D(".55")
try:
    module._account(key, cases[key], rules)
except ValueError:
    pass
else:
    raise AssertionError("below-minimum stressed sale accepted")
print("16 synthetic paths and 11 rejection checks passed")
