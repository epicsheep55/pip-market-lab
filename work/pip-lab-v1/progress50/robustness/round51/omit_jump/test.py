import csv
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import combinations, product
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from module import analyze


def sale(day, value, symbol="SOL"):
    return dict(entry=f"2026-08-{day:02d}T01:00Z", exit=f"2026-08-{day+1:02d}T01:00Z",
                symbol=symbol, debit=".5", credit=str(D(".5") + D(value)), net=str(value))


def run(rows):
    key = ("restart", "kucoin", "0")
    return json.loads(json.dumps(analyze({key: rows}), allow_nan=False))["|".join(key)]


class SaleThreshold(unittest.TestCase):
    def test_exact_zero_and_interchangeable_boundary(self):
        rows = [sale(1, ".1"), sale(3, ".1"), sale(5, ".2"), sale(7, "-.1")]
        x = run(rows[::-1])
        self.assertEqual((x["k"], x["tie_n"], x["tie_used"]), (2, 2, 1))
        self.assertEqual(x["entries"], [rows[2]["entry"], rows[0]["entry"]])
        self.assertEqual((D(x["before"]), D(x["after"])), (D(".1"), D(0)))

    def test_all_ties_required(self):
        x = run([sale(1, ".1"), sale(3, ".1"), sale(5, ".1")])
        self.assertEqual((x["k"], x["tie_n"], x["tie_used"]), (3, 3, 3))

    def test_preexisting_loss_or_flat(self):
        for rows in ([], [sale(1, "0")], [sale(1, ".1"), sale(3, "-.2")]):
            x = run(rows)
            self.assertEqual((x["k"], x["entries"], x["tie_n"], x["tie_used"]), (0, [], 0, 0))
            self.assertEqual(D(x["before"]), sum(D(r["net"]) for r in rows))
            self.assertEqual(x["after"], x["before"])

    def test_strictly_positive_trillionth(self):
        x = run([sale(1, ".2"), sale(3, "-.199999999999")])
        self.assertEqual((x["k"], x["before"], x["tie_n"], x["tie_used"]), (1, "0.000000000001", 1, 1))
        self.assertEqual(D(x["after"]), D("-.199999999999"))

    def test_exhaustive_small_schedules(self):
        for values in product(("-.10", "0", ".05", ".10"), repeat=4):
            rows = [sale(2*i+1, value) for i, value in enumerate(values)]
            x = run(rows)
            amounts = list(map(D, values))
            residuals = [min(sum(amounts) - sum(combo) for combo in combinations(amounts, i))
                         for i in range(5)]
            k = next(i for i, amount in enumerate(residuals) if amount <= 0)
            self.assertEqual(x["k"], k)
            self.assertEqual(D(x["after"]), residuals[k])
            self.assertEqual(D(x["before"]), residuals[max(0, k-1)])

    def test_malformed(self):
        r = sale(1, ".1")
        for rows in ([r, r], [dict(r, net=".01")], [dict(r, settled="8.2")],
                     [dict(r, credit="NaN")], [dict(r, entry="")]):
            with self.assertRaises(ValueError):
                run(rows)


def audit():
    source = HERE.parents[2] / "ideas/round47"
    def pinned(file, digest):
        raw = (source / file).read_bytes()
        assert sha256(raw).hexdigest() == digest
        return raw
    release = json.loads(pinned("Release.json", "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"))
    pinned("Agreement.json", "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a")
    cases = {key: [] for key in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}
    sales = pinned("Sales.csv", release["files"]["Sales.csv"])
    for r in csv.DictReader(StringIO(sales.decode("utf-8-sig"))):
        cases[r["window"], r["feed"], r["micro"]].append(r)
    results = analyze(cases)
    for key, rows in cases.items():
        x = results["|".join(key)]
        entries = x["entries"]
        assert len(set(entries)) == len(entries) == x["k"] and rows
        amounts = {r["entry"]: D(r["net"]) for r in rows}
        assert len(amounts) == len(rows)
        remains = lambda drops: sum(v for k, v in amounts.items() if k not in drops)
        assert remains(entries) == D(x["after"]) <= 0
        assert remains(entries[:-1]) == D(x["before"]) > 0
        assert min(amounts[d] for d in entries) >= max((v for d, v in amounts.items() if d not in entries), default=0)
        symbols = {r["entry"]: r["symbol"] for r in rows}
        print("|".join(key), x["k"], x["before"], x["after"], x["tie_n"], x["tie_used"],
              [(d, symbols[d], str(amounts[d])) for d in entries])


if __name__ == "__main__":
    if sys.argv[1:] == ["--audit"]:
        audit()
    else:
        unittest.main()
