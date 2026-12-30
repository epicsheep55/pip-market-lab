"""Python 3.12 -B. Compare paired rows with all settlements, then try counterexamples."""
from collections import Counter, defaultdict
import csv
from decimal import Decimal as D
import hashlib
import json
from pathlib import Path
import sys
from module import compare, independent, SCALE

BASE = Path(__file__).resolve().parents[3] / "source"


def rows(name, digest):
    path = BASE / name
    with path.open("rb") as data:
        assert hashlib.file_digest(data, "sha256").hexdigest() == digest
    with path.open(encoding="ascii", newline="") as src:
        return list(csv.DictReader(src))


def check():
    accounts = rows("Accounts.csv", "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112")
    sales = rows("Sales.csv", "36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2")
    result = independent(accounts, sales)
    assert len(result) == 16 and json.loads(json.dumps(result)) == result
    by_cell = defaultdict(lambda: defaultdict(dict))
    for r in sales:
        key = "|".join(r[k] for k in ("window", "signal", "mode", "micro"))
        identity = (r["decision"], r["symbol"], r["entry"])
        by_cell[key][identity][r["execution"]] = r
    count = Counter()
    assert by_cell.keys() == result.keys()
    for key, purchases in by_cell.items():
        unpaired, full, common = Counter(), Counter(), Counter()
        minima = []
        strict = 0
        symbol_total = Counter()
        for (_, symbol, _), sides in purchases.items():
            for feed, row in sides.items():
                full[feed] += D(row["net"])
            if len(sides) == 1:
                feed, = sides
                unpaired[feed] += D(sides[feed]["net"])
                count[feed + " only"] += 1
                count["positive singles"] += D(sides[feed]["net"]) > 0
                continue
            k = sides["kucoin"]
            b = sides["binance"]
            strict += (D(k["units"]) == D(b["units"]) and k["exit"] == b["exit"]
                       and k["reason"] == b["reason"])
            u, v = D(k["net"]), D(b["net"])
            common["kucoin"] += u
            common["binance"] += v
            smaller = (u + v - abs(u-v)) / 2
            minima.append(smaller)
            symbol_total[symbol] += smaller
        expected = result[key]
        floor = sum(minima)
        assert (len(minima), strict) == (expected["paired"], expected["strict"])
        assert floor == D(expected["floor"]) <= min(common.values())
        assert floor-max([D(0)] + minima) == D(expected["no_best"])
        assert floor-max([D(0)] + list(symbol_total.values())) == D(expected["no_asset"])
        assert common["binance"]-common["kucoin"] == D(expected["delta"])
        assert all(full[f] == common[f] + unpaired[f] for f in full)
        count["pairs"] += len(minima)
        count["strict"] += strict
        count["singletons present"] += bool(unpaired)
        count["floor above lower complete ledger"] += floor > min(full.values())
        count["unchanged delta"] += D(expected["delta"]) == full["binance"]-full["kucoin"]
        print(key, "paired", len(minima), "singletons net", dict(unpaired),
              "floor", floor, "smaller ledger net", min(full.values()))
    assert count["pairs"]*2 + count["binance only"] + count["kucoin only"] == len(sales)
    print(len(accounts), "accounts,", len(sales), "settlements,", len(result)*6, "fields checked", dict(count))
    for label, bad in (
        ("missing", sales[1:]),
        ("duplicate", [sales[0], sales[0], *sales[2:]]),
        ("bad settlement", [dict(sales[0], settled="8.0"), *sales[1:]]),
        ("no credit", [dict(sales[0], credit=""), *sales[1:]]),
    ):
        try:
            independent(accounts, bad)
        except ValueError:
            continue
        raise AssertionError(label)
    print("Four altered ledger checks passed")


def synthetic():
    def row(cents, units=2, exit_at="x", reason="time"):
        return units, exit_at, reason, cents * (SCALE // 100)
    a, b, c, d = (("d1", "BTC", "e1"), ("d2", "BTC", "e2"),
                  ("d3", "SOL", "e3"), ("d4", "XRP", "e4"))
    # Both sides gain 2 cents, yet taking each smaller result loses 13 cents.
    k, v = {a: row(10), b: row(-8)}, {a: row(-5), b: row(7)}
    shared = compare(k, v)
    assert D(shared["floor"]) == D("-.13") == D(shared["no_asset"]) == D(shared["no_best"])
    assert D(shared["delta"]) == 0
    # The lower full ledger becomes -18 cents, below the unchanged paired floor.
    left, right = k | {c: row(-20)}, v | {d: row(15)}
    assert compare(left, right) == shared
    assert min(sum(r[-1] for r in side.values()) for side in (left, right)) == -18 * (SCALE // 100)
    # Best sale and strongest aggregate including losses need not be the same coin.
    q = {a: row(8), b: row(-5), c: row(5), d: row(-1)}
    out = compare(q, q)
    assert (D(out["floor"]), D(out["no_best"]), D(out["no_asset"])) == (D(".07"), D("-.01"), D(".02"))
    for altered in (row(8, units=1), row(8, exit_at="y"), row(8, reason="stop")):
        result = compare(q, q | {a: altered})
        assert result["paired"] == 4 and result["strict"] == 3
    for key in (("d5", "BTC", "e1"), ("d1", "SOL", "e1"), ("d1", "BTC", "e5")):
        result = compare({a: row(8)}, {key: row(8)})
        assert not result["paired"] and not result["strict"] and D(result["floor"]) == 0
    print("Nine synthetic pairing cases passed")


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__ and sys.dont_write_bytecode
    check()
    synthetic()
