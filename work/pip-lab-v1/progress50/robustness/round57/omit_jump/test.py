import csv
from decimal import Decimal as D
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from module import analyze


def row(date, symbol, gross, net):
    return dict(exit=date+"T00:00Z", symbol=symbol, debit=".5", credit=str(D(".5")+D(net)),
                gross=gross, net=net)


def run(*rows):
    return json.loads(json.dumps(analyze({("daily", "kucoin", "0"): rows})))["daily|kucoin|0"]


class Costs(unittest.TestCase):
    def test_all_sales_of_leader_removed(self):
        x = run(row("2025-08-01", "XRP", ".21", ".20"), row("2025-08-03", "XRP", "-.09", "-.10"),
                row("2025-08-05", "ETH", ".03", ".01"), row("2025-08-07", "SOL", "-.01", "-.02"))["A"]
        self.assertEqual([D(x[k]) for k in ("gross", "cost", "retained_gross", "retained_cost", "retained_net")],
                         list(map(D, (".14", ".05", ".02", ".03", "-.01"))))
        self.assertEqual((x["retained_wins"], x["retained_losses"]), (1, 1))

    def test_recompute_and_tie_by_letter(self):
        x = run(row("2025-11-28", "ZEC", ".11", ".10"), row("2025-11-30", "ETH", ".12", ".10"),
                row("2025-12-01", "ZEC", ".21", ".20"), row("2025-12-05", "ETH", ".12", ".10"))
        self.assertEqual(D(x["A"]["retained_gross"]), D(".11"))
        self.assertEqual(D(x["B"]["retained_gross"]), D(".12"))

    def test_no_profitable_coin_and_break_even(self):
        x = run(row("2026-04-01", "ETH", ".01", "0"), row("2026-04-02", "BTC", ".02", ".01"),
                row("2026-04-03", "BTC", "0", "-.01"))["C"]
        self.assertEqual(x["gross"], x["retained_gross"])
        self.assertEqual(D(x["retained_net"]), 0)
        self.assertEqual((x["retained_wins"], x["retained_losses"]), (1, 1))

    def test_cross_boundary_and_empty(self):
        x = run(dict(row("2026-08-01", "BNB", ".01", "-.001"), entry="2026-07-31T00:00Z"))
        self.assertEqual(x["C"]["cost"], "0")
        self.assertEqual(D(x["D"]["retained_cost"]), D(".011"))

    def test_bad_input(self):
        r = row("2026-05-05", "SOL", ".01", "0")
        for k, value in (("net", "1"), ("gross", "-.01"), ("credit", "NaN"),
                         ("window", "restart"), ("exit", "2026-12-01T00:00Z")):
            with self.subTest(field=k), self.assertRaises(ValueError):
                run(dict(r, **{k: value}))


def audit():
    root = HERE.parents[2]
    def pinned(path, digest):
        data = path.read_bytes()
        assert sha256(data).hexdigest() == digest
        return data
    pinned(root / "evidence/round51/Receipt.json", "1e1ab86457fabdf50bdd54c87542abe53ab1f839061eb86922e9714631c79435")
    periods = json.loads(pinned(root / "ops/Periods.json", "55e53a98c1e67c6b6149d05d490b5f3b177cadbb2898bd4139c2c39e80a4c8ca"))
    groups = (("daily",25,27,29,31,35,37,41,43,47), (49,51,55))
    for rules in groups:
        counts = []
        for rule in rules:
            daily = rule == "daily"
            folder = root / ("source" if daily else f"ideas/round{rule}")
            files = json.loads((folder / ("Receipt.json" if daily else "Release.json")).read_bytes())["files"]
            def read(name):
                for r in csv.DictReader(io.StringIO(pinned(folder / name, files[name]).decode("utf-8-sig"))):
                    if r["window"] != "full" or (daily and (r["mode"] != "daily" or r["signal"] != r["execution"])):
                        continue
                    yield (str(rule) if daily else f"r{rule}", r["signal" if daily else "feed"], r["micro"]), r
            accounts = dict(read("Accounts.csv"))
            assert len(accounts) == 4
            cases = {k: [] for k in accounts}
            for k, r in read("Sales.csv"):
                cases[k].append(r)
            result = analyze(cases)
            gains = [0] * 4
            for key, rows in cases.items():
                acct = accounts[key]
                assert int(acct["sales"]) == len(rows) and not int(acct["missing"]) and not int(acct["unresolved"])
                values = result["|".join(key)]
                for field in ("gross", "cost"):
                    assert sum(D(x[field]) for x in values.values()) == D(acct[field])
                assert sum(D(x["gross"])-D(x["cost"]) for x in values.values()) == D(acct["cash"]) - 8
                for i, (block, x) in enumerate(values.items()):
                    gains[i] += D(x["gross"]) > D(x["cost"])
                    gross, net = D(x["retained_gross"]), D(x["retained_net"])
                    counts.append((block, gross > 0, net > 0, net == 0))
            if str(rule) in periods:
                assert gains == [v["gain"] for v in periods[str(rule)]["full"]["bars"]]
        for block in ("A","B","C","D","total"):
            test = [x for x in counts if x[0] == block or block == "total"]
            print(rules[0], block, len(test), "gross positive", sum(g for _,g,n,z in test),
                  "erased",sum(g and not n for _,g,n,z in test), "to zero",sum(g and z for _,g,n,z in test),
                  "net positive",sum(n for _,g,n,z in test))


if __name__ == "__main__":
    if sys.argv[1:] == ["--audit"]:
        audit()
    else:
        unittest.main()
