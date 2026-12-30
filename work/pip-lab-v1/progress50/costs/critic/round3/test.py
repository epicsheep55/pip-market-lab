"""No fixed charge. Omit recorded trades only. Python 3.12 -B."""
import csv
from collections import defaultdict
from decimal import Decimal as D, getcontext
from pathlib import Path
import sys

assert sys.version_info[:2] == (3, 12) and __debug__
getcontext().prec = 60
ROOT = Path(__file__).resolve().parents[3]
RULES = ("original", "robustness/omit_jump", "costs/impulse")


def review(file, column, period, units, sell, closed):
    ledgers = {rule: [] for rule in RULES}
    balances = dict.fromkeys(RULES, D(8))
    with (ROOT / file).open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            rule = row["rule"]
            if row[column] != period or row["micro"] != "0" or rule not in ledgers:
                continue
            buy, sale = (D(row[units]) * D(row[k]) for k in ("buy", sell))
            debit, credit, gross = (D(row[k]) for k in ("debit", "credit", "gross"))
            assert debit == buy * D("1.001") and credit == sale * D("0.999")
            net = credit - debit
            cost = gross - (sale - buy) + (sale + buy) / 1000
            assert net == D(row["net"]) == gross - cost and cost >= 0
            balances[rule] += net
            assert balances[rule] == D(row[closed])
            ledgers[rule].append((row["symbol"], net, gross, cost))
    for rule, book in ledgers.items():
        by_coin = defaultdict(D)
        for coin, net, _, _ in book:
            by_coin[coin] += net
        top = max(by_coin, key=by_coin.get)
        assert list(by_coin.values()).count(by_coin[top]) == 1
        print(period, rule, "strongest", top, "net", by_coin[top])
        for omit in (None, top):
            kept = [x for x in book if x[0] != omit]
            net, gross, cost = (sum(x[i] for x in kept) for i in (1, 2, 3))
            assert net == gross - cost == balances[rule] - 8 - by_coin.get(omit, 0)
            print(" omit", omit, "sales", len(kept), "net", net, "gross", gross,
                  "cost", cost, "loses even at zero cost", gross < 0)


review("Sales.csv", "span", "all", "units", "sell", "settled")
review("transfer/Sales.csv", "period", "early", "quantity", "sale", "closed")
