"""Fixed recorded trades only. Python 3.12 -B. No price or signal replay."""
import csv
from decimal import Decimal as D, getcontext
from pathlib import Path
import sys

assert sys.version_info[:2] == (3, 12) and __debug__
getcontext().prec = 60
ROOT = Path(__file__).resolve().parents[3]
books = {"0": {}, "3100": {}}
balances = dict.fromkeys(books, D(8))
with (ROOT / "Sales.csv").open(encoding="utf-8-sig", newline="") as stream:
    for row in csv.DictReader(stream):
        tier = row["micro"]
        if row["rule"] != "robustness/omit_jump" or row["span"] != "all" or tier not in books:
            continue
        book = books[tier]
        key = row["symbol"], row["entry"]
        assert key not in book
        if book:
            assert book[next(reversed(book))]["exit"] < row["entry"]
        book[key] = row
        q, buy, sell = (D(row[f]) for f in ("units", "buy", "sell"))
        fee = D(tier) / 10**6
        assert q * buy * D("1.001") + fee == D(row["debit"])
        assert q * sell * D("0.999") - fee == D(row["credit"])
        row["price_gain"] = q * (sell - buy)
        row["proportional"] = q * (buy + sell) / 1000
        row["before_fixed"] = row["price_gain"] - row["proportional"]
        assert row["before_fixed"] - 2*fee == D(row["net"])
        balances[tier] += D(row["net"])
        assert balances[tier] == D(row["settled"])

a, b = books.values()
common = a.keys() & b.keys()
missing, added = a.keys() - b.keys(), b.keys() - a.keys()
print("Shared", len(common), "missing", missing, "added", added)
assert len(missing) == 1 and not added
lost, = missing
assert not any(k[1] == lost[1] for k in b)
smaller = set()
for k in common:
    assert all(a[k][s] == b[k][s] for s in ("decision", "exit", "reason", "buy", "sell"))
    q0, q1 = D(a[k]["units"]), D(b[k]["units"])
    assert q1 <= q0
    if q1 < q0:
        smaller.add(k)
    assert q0 * D(b[k]["gross"]) == q1 * D(a[k]["gross"])
print("Unchanged units", len(common - smaller), "smaller", len(smaller))


def total(book, keys, field):
    return sum((D(book[k][field]) for k in book.keys() & keys), D(0))


for label, group in (("smaller", smaller), ("unchanged", common-smaller), ("missing", missing)):
    for field in ("gross", "price_gain", "proportional", "before_fixed", "net"):
        print(label, field, total(b, group, field) - total(a, group, field))

best = max(a, key=lambda k: D(a[k]["net"]))
for book in (a, b):
    assert best == max(book, key=lambda k: D(book[k]["net"]))
    assert D(book[best]["net"]) > 0
    print("Best", best, book[best]["net"])
change = sum((D(b[k]["units"]) - D(a[k]["units"])) *
             (D(a[k]["sell"])*D("0.999") - D(a[k]["buy"])*D("1.001"))
             for k in smaller) - D(a[lost]["net"])
assert best not in smaller
for label, keys in (("intact", set(a)), ("without best", a.keys() - {best})):
    fixed = len(keys & common) * D("0.0062")
    net0, net1 = (total(x, keys, "net") for x in (a, b))
    assert net1 - net0 == change - fixed
    print(label, "net", net0, net1, "delta", net1-net0, "before fixed delta", change, "fixed", fixed)
    for field in ("gross", "price_gain", "proportional", "before_fixed"):
        print(" ", field, total(a, keys, field), total(b, keys, field))

# A conditional affordability check only. Sales do not specify a rejection reason,
# previous close, allowed minimum, available step or which eligibility test failed.
same_debit = D(a[lost]["debit"]) + D("0.0031")
print("Same missing lot debit", same_debit, "above assumed $0.62 cap", same_debit - D("0.62"))
