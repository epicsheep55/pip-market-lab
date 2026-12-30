"""Remove only recorded positive contributions in the eight matched daily cases."""
import csv
import hashlib
from collections import Counter
from decimal import Decimal as D, localcontext
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "source/Accounts.csv": "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    "source/Sales.csv": "36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2",
}
KEYS = tuple("|".join(k) for k in product(("full","restart"),("kucoin","binance"),("0","200")))


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _groups(path):
    raw = (ROOT/path).read_bytes()
    _require(hashlib.sha256(raw).hexdigest() == SOURCES[path], "Changed source "+path)
    groups = {key:[] for key in KEYS}
    for r in csv.DictReader(raw.decode("ascii").splitlines(), strict=True):
        if r["signal"] != r["execution"] or r["mode"] != "daily":
            continue
        key = "|".join((r["window"],r["signal"],r["micro"]))
        _require(key in groups, "Unexpected matched daily case")
        groups[key].append(r)
    return groups


def _remove(trades):
    """Input tuples contain the symbol, ordered UTC exit and signed after-cost gain."""
    coins = Counter()
    winner = None
    for index, (symbol, _, gain) in enumerate(trades):
        coins[symbol] += gain
        if gain > 0 and (winner is None or gain > trades[winner][2]):
            winner = index
    top = min((s for s in coins if coins[s] > 0), key=lambda s:(-coins[s], s), default="")
    symbol, exit_at, best = trades[winner] if winner is not None else ("",None,D(0))
    best_coin = coins[top] if top else D(0)
    sale_rest = sum((net for i,(_,_,net) in enumerate(trades) if i != winner), D(0))
    coin_rest = sum((net for s,_,net in trades if s != top), D(0))
    total = sum(coins.values(), D(0))
    _require(sale_rest == total-best and coin_rest == total-best_coin, "Omission mismatch")
    cases = dict(no_best=format(8+sale_rest,"f"), no_asset=format(8+coin_rest,"f"), top=top,
                 best_sale=format(best,"f"), best_coin=format(best_coin,"f"))
    details = dict(best_sale_symbol=symbol, best_sale_exit_utc=exit_at,
                   net_without_best=format(sale_rest,"f"), net_without_top=format(coin_rest,"f"))
    return cases, details


def _audit(account, rows):
    _require(account["missing"] == account["unresolved"] == "0"
             and int(account["sales"]) == len(rows), "Missing sale or incomplete account")
    trades, previous, cash = [], "", D(8)
    for r in rows:
        _require(previous < r["decision"] < r["entry"] <= r["exit"], "Unordered sale")
        previous = r["exit"]
        gain = D(r["credit"]) - D(r["debit"])
        cash += gain
        _require(gain == D(r["net"]) and cash == D(r["settled"]), "Net mismatch")
        trades.append((r["symbol"], r["exit"], gain))
    _require(cash == D(account["cash"]), "Cash mismatch")
    result, details = _remove(trades)
    _require(result["top"] == account["top"]
             and all(D(result[k]) == D(account[k]) for k in ("no_best","no_asset")),
             "Reviewed omission mismatch")
    return result, details


def proof():
    accounts, sales = _groups("source/Accounts.csv"), _groups("source/Sales.csv")
    cases, details = {}, {}
    with localcontext() as ctx:
        ctx.prec = 50
        for key in KEYS:
            account, = accounts[key]
            cases[key], details[key] = _audit(account, sales[key])
    return dict(cases=cases, details=details,
                method="Each omission keeps the other recorded trades fixed. Best sale and coin "
                       "are positive net contributions. An empty top means none was positive.",
                limit="The restart overlaps the full history. These are separate simulated "
                      "cash balances, with no replacement selections or independent new trades.")
