"""Read-only PIP-452 check of booked after-cost KuCoin minus Binance differences."""
import csv
from decimal import Decimal as D, Inexact, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / "relay128/ideas"
PINS = {
    "Sales.csv": "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f",
    "Accounts.csv": "06ecbeac7264035a7f3dbc4fe8f74ba0d8e804d20389868efdfa98aa2175595a",
    "breadth/Schedule.csv": "f194086a83480e943a079bb411b6e233962528cc6c8618a206c40de0d74fa53c",
}
FEEDS = ("kucoin", "binance")
PAIRS = tuple(product(("full", "restart"), ("0", "200")))
GROUPS = ("same_coin_same_hold", "same_coin_different_hold", "different_coin",
          "kucoin_only", "binance_only")
HEADER = "window micro group decisions kucoin_count binance_count kucoin_net binance_net delta".split()


def rows(name):
    data = (SOURCE/name).read_bytes()
    if sha256(data).hexdigest() != PINS[name]:
        raise ValueError(f"Source mismatch: {name}")
    return csv.DictReader(StringIO(data.decode("ascii")))


def category(a, b):
    if not a or not b:
        return "kucoin_only" if a else "binance_only"
    if a[0] != b[0]:
        return "different_coin"
    return "same_coin_same_hold" if a[1] == b[1] else "same_coin_different_hold"


def records():
    holds = {}
    for r in rows("breadth/Schedule.csv"):
        key = r["feed"], r["decision"]
        assert key not in holds
        holds[key] = r["symbol"], r["hours"]
    books = {(w,m,f): {} for w,m in PAIRS for f in FEEDS}
    for r in rows("Sales.csv"):
        key = r["window"], r["micro"], r["feed"]
        t = r["decision"]
        symbol, hold = holds[r["feed"], t]
        assert symbol == r["symbol"] and symbol and hold in ("24","72")
        assert t not in books[key], (key,t)
        net = D(r["net"])
        assert net == D(r["credit"]) - D(r["debit"])
        books[key][t] = (symbol, hold, net, D(r["settled"]))
    closing = {}
    for r in rows("Accounts.csv"):
        key = r["window"], r["micro"], r["feed"]
        assert key not in closing and r["missing"] == r["unresolved"] == "0"
        assert not r["problem"] and D(r["outstanding_debit"]) == 0
        assert int(r["sales"]) == len(books[key])
        cash = D(8)
        for t in sorted(books[key]):
            cash += books[key][t][2]
            assert cash == books[key][t][3]
        assert cash == D(r["cash"])
        closing[key] = cash
    assert books.keys() == closing.keys()
    return books, closing


def render():
    with localcontext() as ctx:
        ctx.prec = 50
        ctx.traps[Inexact] = True
        books, closing = records()
        stream = StringIO(newline="")
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(HEADER)
        for w,m in PAIRS:
            a,b = (books[w,m,f] for f in FEEDS)
            left,right = (closing[w,m,f] for f in FEEDS)
            times = a.keys() | b.keys()
            classes = {c: [] for c in GROUPS}
            for t in sorted(times):
                classes[category(a.get(t), b.get(t))].append(t)
            total = [0,0,0,D(0),D(0),D(0)]
            for group, dates in classes.items():
                aa,bb = ([book[t][2] for t in dates if t in book] for book in (a,b))
                first,second = sum(aa,D(0)),sum(bb,D(0))
                counts = [len(dates),len(aa),len(bb)]
                amounts = [first,second,first-second]
                serialized = [format(value,".12f") for value in amounts]
                assert list(map(D,serialized)) == amounts
                writer.writerow([w,m,group,*counts,*serialized])
                total = [x+y for x,y in zip(total,counts+amounts,strict=True)]
            assert total == [len(times),len(a),len(b),left-8,right-8,left-right], (w,m)
        return stream.getvalue().encode("ascii")


def verify():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    expected = render()
    if (HERE/"Bridge.csv").read_bytes() != expected:
        raise ValueError("Bridge.csv differs from the pinned settlements")
    print("PIP-452 verified 20 categories, eight account balances and four signed differences.")


if __name__ == "__main__":
    verify()
