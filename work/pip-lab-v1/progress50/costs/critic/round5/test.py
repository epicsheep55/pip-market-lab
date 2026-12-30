"""Check recorded dollar changes, holding each account's own trades fixed."""
from collections import defaultdict
import csv
from decimal import Decimal as D, getcontext
import json
from pathlib import Path
import sys
from typing import NamedTuple

assert sys.version_info[:2] == (3, 12) and __debug__
getcontext().prec = 60
ROOT = Path(__file__).resolve().parents[3] / "affordable"
assert json.loads((ROOT / "Agreement.json").read_text(encoding="utf-8"))["match"] is True
PERIODS = ("early", "later")
CHARGES = (0, 200, 310, 3100)
STRATEGIES = ("usual", "size")
keys = [(p, f, s) for p in PERIODS for f in CHARGES for s in STRATEGIES]


class Result(NamedTuple):
    gross: D
    adverse_and_tick: D
    proportional: D
    fixed: D
    net: D


def selected(filename):
    with (ROOT / filename).open(encoding="utf-8-sig", newline="") as stream:
        for r in csv.DictReader(stream):
            k = r["period"], int(r["micro"]), r["strategy"]
            if k in keys:
                yield k, r


def sums(items):
    return Result(*(sum((x[i] for x in items), D(0)) for i in range(5)))


accounts = {}
for k, row in selected("Accounts.csv"):
    assert k not in accounts
    accounts[k] = row
assert set(keys) == accounts.keys()
books = {k: {} for k in keys}
cash = {k: D(8) for k in keys}
last = {k: "" for k in keys}
for k, r in selected("Sales.csv"):
    pick = r["symbol"], r["entry"]
    assert pick not in books[k] and last[k] < r["decision"] < r["entry"] <= r["exit"]
    last[k] = r["exit"]
    fee = D(k[1]) / 10**6
    quantity = D(r["units"])
    bought, sold = (quantity * D(r[n]) for n in ("buy", "sell"))
    assert bought >= D("0.42") and D(r["debit"]) <= min(D("0.62"), cash[k]/10)
    assert bought * D("1.001") + fee == D(r["debit"])
    assert sold * D("0.999") - fee == D(r["credit"])
    gross, net = D(r["gross"]), D(r["credit"]) - D(r["debit"])
    friction = gross - (sold - bought)
    proportional = (sold + bought) / 1000
    assert friction >= 0 and gross - friction - proportional - 2*fee == net == D(r["net"])
    books[k][pick] = Result(gross, friction, proportional, 2*fee, net)
    cash[k] += net
    assert cash[k] == D(r["settled"])

totals = {}
for k in keys:
    account, book = accounts[k], books[k]
    totals[k] = t = sums(book.values())
    assert len(book) == int(account["sales"]) and int(account["missing"]) == int(account["unresolved"]) == 0
    assert D(account["cash"]) == cash[k] == D(8) + t.net and t.net == D(account["total_net"])
    assert t.gross == D(account["gross"])
    assert t.adverse_and_tick + t.proportional + t.fixed == D(account["cost"]) == t.gross - t.net
    symbol_net = defaultdict(D)
    for (symbol, _), x in book.items():
        symbol_net[symbol] += x.net
    top = max(symbol_net, key=symbol_net.get)
    assert list(symbol_net.values()).count(symbol_net[top]) == 1
    assert max(D(0), symbol_net[top]) == D(account["asset_gain"]) == cash[k] - D(account["no_asset"])
    keep = list(book.values())
    if k[0] == "later":
        assert top == "ZEC" and symbol_net[top] > 0
        keep = [x for (s, _), x in book.items() if s != top]
        assert sums(keep).gross < 0
    else:
        assert t.net < 0 < t.gross
    print(*k, "intact" if k[0] == "early" else "minus " + top,
          "sales", len(keep), "net", sums(keep).net, "zero-expense", sums(keep).gross)

for period in PERIODS:
    for micro in CHARGES:
        a, b = [(period, micro, s) for s in STRATEGIES]
        usual, size = books[a], books[b]
        shared = usual.keys() & size.keys()
        old, added = usual.keys() - shared, size.keys() - shared
        assert all(usual[t] == size[t] for t in shared)
        loss = sums([usual[t] for t in old])
        gain = sums([size[t] for t in added])
        delta = Result(*(y-x for x, y in zip(totals[a], totals[b])))
        assert delta == Result(*(y-x for x, y in zip(loss, gain)))
        assert delta.fixed == 2 * D(micro) * (len(added) - len(old)) / 10**6
        assert delta.net == cash[b] - cash[a] == D(accounts[b]["delta"])
        assert delta.net == delta.gross - delta.adverse_and_tick - delta.proportional - delta.fixed
        same_time = {t for _, t in old} & {t for _, t in added}
        print(period, micro, "shared/displaced/added", len(shared), len(old), len(added),
              "different coin same time", len(same_time), "displaced/added net", loss.net, gain.net)
        print("size minus usual", delta, "adverse + percentage", delta.adverse_and_tick + delta.proportional)
print("Reconciled", len(keys), "ledgers and", sum(map(len, books.values())), "sale rows")
