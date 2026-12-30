import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
import io
from itertools import product
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from module import analyze


def leg(lag, amounts):
    rows = []
    for date, value in amounts.items():
        decision = datetime.fromisoformat(date) + timedelta(hours=18)
        rows.append(dict(decision=decision.strftime("%Y-%m-%dT%H:%MZ"), symbol="SOL", cap=".62",
                         entry=(decision + timedelta(hours=lag)).strftime("%Y-%m-%dT%H:%MZ"),
                         debit=".50", credit=str(D(".50") + D(value)), net=value))
    return dict(reviews=[], sales=rows, account=dict(sales=str(len(rows)), missing="0", unresolved="0",
                cash=str(D(8) + sum(D(v) for v in amounts.values()))))


def run(one, two):
    key = "restart", "kucoin", "0"
    return json.loads(json.dumps(analyze({key: {1: one, 2: two}})))["|".join(key)]


class Paired(unittest.TestCase):
    def test_month_resets_and_one_sided(self):
        one = leg(1, {"2026-08-31": ".01", "2026-09-01": ".02", "2026-09-04": ".04", "2026-09-06": "-.05"})
        two = leg(2, {"2026-08-31": ".04", "2026-09-01": ".01", "2026-09-04": ".01", "2026-09-08": ".01"})
        x = run(one, two)
        self.assertEqual((x["shared"], x["one_only"], x["two_only"]), (3, 1, 1))
        for name, amount in (("odd", ".02"), ("even", "-.03"), ("min", "-.04"),
                             ("max", ".03"), ("common", "-.01")):
            self.assertEqual(D(x[name + "_delta"]), D(amount))

    def test_bruteforce_bounds(self):
        dates = [f"2026-09-{i:02d}" for i in (1, 3, 6, 8, 10)]
        base = (".01", "-.11", "0", ".03", "-.02")
        extra = (".02", "-.07", "-.002", ".03", "-.03")
        x = run(leg(1, dict(zip(dates, base))), leg(2, dict(zip(dates, extra))))
        outcomes = [sum(map(D, terms)) - sum(map(D, base)) for terms in product(*zip(base, extra))]
        self.assertEqual((D(x["min_delta"]), D(x["max_delta"])), (min(outcomes), max(outcomes)))
        self.assertEqual(D(x["odd_delta"]) + D(x["even_delta"]), D(x["common_delta"]))

    def test_no_overlap(self):
        x = run(leg(1, {"2026-08-03": ".10"}), leg(2, {"2026-08-04": ".08"}))
        self.assertEqual(x["shared"], 0)
        self.assertTrue(all(v == "0" for k, v in x.items() if k.endswith("_delta")))

    def test_positive_negative_and_zero(self):
        for change in (".000000000001", "0", "-.000000000001"):
            x = run(leg(1, {"2026-10-10": "0"}), leg(2, {"2026-10-10": change}))
            self.assertEqual(D(x["min_delta"]), min(0, D(change)))
            self.assertEqual(D(x["max_delta"]), max(0, D(change)))
            self.assertEqual(D(x["even_delta"]), D(change))

    def test_bad_records(self):
        for field, value in (("symbol", "ETH"), ("cap", ".61"), ("entry", "2026-08-03T19:00Z"),
                             ("credit", "NaN"), ("net", "0")):
            a, b = (leg(i, {"2026-08-03": ".01"}) for i in (1, 2))
            b["sales"][0][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                run(a, b)
        a, b = (leg(i, {}) for i in (1, 2))
        b["account"]["unresolved"] = "1"
        with self.assertRaises(ValueError):
            run(a, b)


def audit():
    # Only the sealed control sales and account summaries, no raw price archive.
    sources = (
        ("round47", "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c"),
        ("round51", "9d6234043d1b170e7c9915ef1d93db71996d5ffe5bac1cb1bc709e7db1a9c119"))
    cases = {k: {} for k in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}
    for lag, (folder, digest) in enumerate(sources, 1):
        root = HERE.parents[2] / "ideas" / folder
        raw = (root / "Release.json").read_bytes()
        assert sha256(raw).hexdigest() == digest
        files = json.loads(raw)["files"]
        for name in ("Accounts.csv", "Sales.csv"):
            raw = (root / name).read_bytes()
            assert sha256(raw).hexdigest() == files[name]
            for row in csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))):
                case = cases[row["window"], row["feed"], row["micro"]]
                if name == "Accounts.csv":
                    assert lag not in case
                    case[lag] = dict(account=row, sales=[])
                else:
                    case[lag]["sales"].append(row)
    for key, x in analyze(cases).items():
        print(key, x)


if __name__ == "__main__":
    if sys.argv[1:] == ["--audit"]:
        audit()
    else:
        unittest.main()
