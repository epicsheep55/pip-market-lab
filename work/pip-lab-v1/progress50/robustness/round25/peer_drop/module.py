"""Check fixed-trade coin removals in the 32 released source accounts."""
from collections import Counter
from decimal import Decimal, localcontext
from itertools import product


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _amount(row, column):
    value = Decimal(row[column])
    _require(value.is_finite(), "Nonfinite " + column)
    return value


def _key(row):
    return tuple(row[field] for field in ("window", "signal", "execution", "mode", "micro"))


def _ledger(account, rows):
    _require(account["missing"] == account["unresolved"] == "0", "Incomplete ledger")
    _require(len(rows) == int(account["sales"]), "Sale count mismatch")
    totals = Counter()
    cash = Decimal(8)
    prior_exit = ""
    for row in sorted(rows, key=lambda sale: sale["entry"]):
        coin = row["symbol"]
        _require(coin in ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"), "Invalid symbol")
        _require(prior_exit < row["entry"] <= row["exit"], "Duplicate or overlapping trade")
        prior_exit = row["exit"]
        credit, debit = _amount(row, "credit"), _amount(row, "debit")
        net = credit - debit
        _require(credit > 0 and debit > 0 and net == _amount(row, "net"), "Invalid net")
        totals[coin] += net
        cash += net
        _require(cash == _amount(row, "settled"), "Settlement mismatch")
    _require(cash == _amount(account, "cash"), "Cash mismatch")
    top = min((c for c in totals if totals[c] > 0), key=lambda c: (-totals[c], c), default="")
    residual = sum((v for c, v in totals.items() if c != top), Decimal(8))
    _require(top == account["top"], "Leader mismatch")
    _require(residual == _amount(account, "no_asset"), "Deletion mismatch")
    return {"top": top, "removed": str(totals[top]), "no_asset": str(residual),
            "margin": str(residual - 8), "pass": residual > 8}


def check(accounts, sales, reviews):
    feeds = ("kucoin", "binance")
    keys = list(product(("full", "restart"), feeds, feeds, ("daily", "continuation"), ("0", "200")))
    by_key = {_key(row): row for row in accounts}
    _require(len(accounts) == len(keys) and set(by_key) == set(keys), "Expected 32 distinct accounts")
    groups = {key: [] for key in keys}
    for row in sales:
        key = _key(row)
        _require(key in groups, "Unrecognized ledger")
        groups[key].append(row)
    with localcontext() as context:
        context.prec = 50
        results = {key: _ledger(by_key[key], groups[key]) for key in keys}
    matched = {f"{signal}/{micro}": result
               for (window, signal, execution, mode, micro), result in results.items()
               if window == "full" and signal == execution and mode == "continuation"}
    full = [v for k, v in results.items() if k[0] == "full"]
    margins = [Decimal(v["margin"]) for v in full]
    wins = sum(v["pass"] for v in matched.values())
    return {"checked": len(results), "sales": len(sales), "passed": wins == 4,
            "tests": len(matched), "matched_coin_passes": wins, "matched": matched,
            "full_above_8": sum(v["pass"] for v in full), "full_count": len(full),
            "full_margin_range": [str(min(margins)), str(max(margins))],
            "leaders": {w: dict(Counter(v["top"] or "none" for k, v in results.items() if k[0] == w))
                        for w in ("full", "restart")}}
