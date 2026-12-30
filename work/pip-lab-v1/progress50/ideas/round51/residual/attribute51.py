"""Reconcile existing settlements by decision and coin. Never load a price series."""
from collections import defaultdict
import csv
from datetime import datetime, timedelta
from decimal import Decimal, localcontext
from fractions import Fraction as Q
from hashlib import file_digest, sha256
from itertools import product
import json
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
release = here.parent
prior = release.parent / "round47"
COINS = "BNB BTC ETH SOL TAO XRP ZEC".split()
KEYS = list(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
CID = ["window", "feed", "micro"]
H = timedelta(hours=1)
PLAN = "15f38d96dee957f4b878a78446c3dcf5bd43df5e9002d84743064dbda9299060"
R47 = "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a"
R47_RELEASE = "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"
FIELDS = ("shared lost added resized price_effect quantity_effect cost_effect "
          "shared_delta lost_delta added_delta total_delta old_net new_net").split()


def show(x):
    if isinstance(x, Q):
        with localcontext() as ctx:
            ctx.prec = 60
            return format(Decimal(x.numerator) / Decimal(x.denominator), ".18f")
    return x


def amounts(row):
    units, gross = Q(row["units"]), Q(row["gross"])
    net = Q(row["credit"]) - Q(row["debit"])
    assert units > 0 and net == Q(row["net"]) and gross >= net
    return units, gross/units, gross-net, net


def effect(old, new):
    """Only shared decisions receive a price/size split. Costs are signed savings."""
    assert old or new
    zero = Q(0)
    if old is None:
        net = amounts(new)[3]
        return [0, 0, 1, 0, zero, zero, zero, zero, zero, net, net, zero, net]
    if new is None:
        net = amounts(old)[3]
        return [0, 1, 0, 0, zero, zero, zero, zero, -net, zero, -net, net, zero]
    assert old["decision"] == new["decision"] and old["symbol"] == new["symbol"]
    q0, move0, cost0, n0 = amounts(old)
    q1, move1, cost1, n1 = amounts(new)
    price = q0 * (move1 - move0)
    size = (q1 - q0) * move1
    saved = cost0 - cost1
    assert price + size == Q(new["gross"]) - Q(old["gross"])
    assert price + size + saved == n1 - n0
    return [1, 0, 0, int(q0 != q1), price, size, saved, n1-n0, zero, zero, n1-n0, n0, n1]


def summed(changes):
    result = [sum(column) for column in zip(*changes, strict=True)] if changes else [0]*len(FIELDS)
    assert result[4]+result[5]+result[6] == result[7]
    assert sum(result[7:10]) == result[10] == result[12]-result[11]
    return result


def checked_book(sales, reviews, lag):
    assert set(sales) == {t for t, r in reviews.items() if r["status"] == "bought"}
    cash, occupied = Q(8), ""
    for t, r in reviews.items():
        assert r["status"] in ("blank", "busy", "late", "close", "open", "bought")
        assert (r["status"] == "blank") == (not r["symbol"])
        if not r["symbol"]:
            continue
        assert (r["status"] == "busy") == (t <= occupied)
        if t not in sales:
            continue
        sale = sales[t]
        assert t == sale["decision"] and sale["symbol"] == r["symbol"] in COINS
        d, entry, exit_time = map(datetime.fromisoformat, (t, sale["entry"], sale["exit"]))
        assert d + lag*H == entry <= exit_time <= entry + 24*H
        assert sale["reason"] in ("stop", "time")
        assert (sale["reason"] == "time") == (exit_time == entry + 24*H)
        cash += amounts(sale)[3]
        assert Q(sale["settled"]) == cash
        occupied = sale["exit"]
    return cash


def compare(old, new, before, after):
    assert list(before) == list(after) == sorted(before)
    first = checked_book(old, before, 1)
    second = checked_book(new, after, 2)
    changes, exits = defaultdict(list), defaultdict(list)
    moved_stops = 0
    for t, a in before.items():
        b = after[t]
        assert a["symbol"] == b["symbol"]
        if t not in old and t not in new:
            continue
        left, right = old.get(t), new.get(t)
        values = effect(left, right)
        changes[a["symbol"]].append(values)
        reasons = tuple(s["reason"] if s else "absent" for s in (left, right))
        if reasons == ("stop", "stop") and left["exit"] != right["exit"]:
            moved_stops += 1
        exits[reasons].append(values)
    by_name = {s: summed(changes[s]) for s in COINS}
    by_exit = {pair: summed(exits[pair]) for pair in product(("stop", "time", "absent"), repeat=2)
               if pair != ("absent", "absent")}
    total = summed(list(by_name.values()))
    assert total == summed(list(by_exit.values()))
    assert total[0]+total[1] == len(old) and total[0]+total[2] == len(new)
    assert total[10] == second-first
    zec = by_name["ZEC"][10]
    return total+[zec, total[10]-zec, moved_stops], by_name, by_exit


def overlap(full, restart):
    boundary = "2026-08-01T00:00Z"
    assert all(t >= boundary for t in restart)
    repeated = full.keys() & restart.keys()
    recent = {t for t in full if t >= boundary}
    for t in repeated:
        for field in ("symbol", "entry", "exit", "reason"):
            assert full[t][field] == restart[t][field]
        for field in ("units", "buy", "sell", "debit", "credit", "gross", "net", "cap"):
            assert Q(full[t][field]) == Q(restart[t][field])
    return [len(full), len(restart), len(repeated), len(recent-repeated),
            len(restart.keys()-repeated), len(full.keys() | restart.keys()),
            sum((amounts(full[t])[3] for t in repeated), Q(0))]


def check(path, pin):
    with path.open("rb") as f:
        assert file_digest(f, "sha256").hexdigest() == pin


def load(folder, pin):
    path = folder / "Agreement.json"
    check(path, pin)
    files = json.loads(path.read_bytes())["files"]
    result = []
    for name in ("Accounts.csv", "Sales.csv", "Reviews.csv"):
        check(folder/name, files[name])
        cases = {k: {} for k in KEYS}
        with (folder/name).open(encoding="ascii", newline="") as f:
            for row in csv.DictReader(f):
                k = row["window"], row["feed"], row["micro"]
                t = row.get("decision", "")
                assert t not in cases[k]
                cases[k][t] = row
        result.append(cases)
    return result


def exact(row):
    return [*map(show, row), *(str(x) for x in row[4:7])]


def report(pin):
    check(release/"Plan.md", PLAN)
    check(prior/"Release.json", R47_RELEASE)
    a, old, before = load(prior, R47)
    b, new, after = load(release, pin)
    fractions = [name+"_exact" for name in FIELDS[4:7]]
    summaries = [CID + FIELDS + ["zec_delta", "other_delta", "moved_stops"] + fractions]
    symbols = [CID + ["symbol"] + FIELDS + fractions]
    exits = [CID + ["old_exit", "new_exit"] + FIELDS + fractions]
    repeated = ["strategy feed micro full_sales restart_sales repeated suffix_only restart_only distinct repeated_net".split()]
    for k in KEYS:
        assert len(before[k]) == (1948 if k[0] == "full" else 488)
        result, coins, reasons = compare(old[k], new[k], before[k], after[k])
        for account, book, net in ((a[k][""], old[k], result[11]), (b[k][""], new[k], result[12])):
            assert account["missing"] == account["unresolved"] == "0"
            assert Q(account["cash"]) == Q(8) + net and int(account["sales"]) == len(book)
            gross = sum((Q(r["gross"]) for r in book.values()), Q(0))
            assert gross == Q(account["gross"]) and gross-net == Q(account["cost"])
        summaries.append([*k, *exact(result)])
        symbols.extend([*k, s, *exact(values)] for s, values in coins.items())
        exits.extend([*k, *r, *exact(values)] for r, values in reasons.items())
    for name, book in (("PIP-388", old), ("PIP-403", new)):
        for feed, fee in product(("kucoin", "binance"), ("0", "200")):
            r = overlap(book["full",feed,fee], book["restart",feed,fee])
            repeated.append([name, feed, fee, *map(show, r)])
    outputs = {"Attribution.csv": summaries, "Symbols.csv": symbols, "Exits.csv": exits,
               "Repeated.csv": repeated}
    assert not any((here/name).exists() for name in outputs)
    for name, table in outputs.items():
        assert all(len(row) == len(table[0]) for row in table)
        with (here/name).open("x", encoding="ascii", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(table)
        print(name, len(table)-1, sha256((here/name).read_bytes()).hexdigest())


if __name__ == "__main__":
    assert len(sys.argv) == 3 and sys.argv[1] == "--release"
    report(sys.argv[2])
