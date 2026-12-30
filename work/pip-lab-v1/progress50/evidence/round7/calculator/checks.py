"""Verify input rules, frozen choices, controls and transaction arithmetic independently."""
import csv
import json
import unittest
from collections import Counter, defaultdict
from decimal import Decimal as D

from freeze import HERE, RAW, STRATEGIES, TICKERS, WEEK, digest, read_rows, support
from settle import OLD, c, frozen, read, r


class InputTests(unittest.TestCase):
    def test_no_support_from_abstentions(self):
        self.assertEqual(support("", [""] * 8), ("", ""))
        self.assertEqual(support("BTC", [""] * 8), ("", ""))
        self.assertEqual(support("", ["ETH"] + [""] * 7), ("", ""))

    def test_matching_weekly_vote(self):
        self.assertEqual(support("SOL", ["SOL"] + [""] * 7), ("SOL", "SOL"))
        self.assertEqual(support("SOL", ["SOL", "ETH", "ETH"] + [""] * 5), ("SOL", ""))

    def test_plurality_can_disagree(self):
        self.assertEqual(support("SOL", ["SOL", "ETH", "ETH", "ETH"] + [""] * 4), ("SOL", "ETH"))
        self.assertEqual(support("", ["BNB", "BNB"] + [""] * 6), ("", "BNB"))
        self.assertEqual(support("ETH", ["BNB", "BNB"] + [""] * 6), ("", "BNB"))
        self.assertEqual(support("", ["ETH", "SOL", "ETH", "SOL"] + [""] * 4), ("", ""))

    def test_wrong_panel_size(self):
        for n in (7, 9):
            with self.assertRaises(ValueError):
                support("ETH", ["ETH"] * n)

    def test_malformed_lists(self):
        good = "rule,decision_utc,symbol\noriginal,A,BTC\noriginal,B,\nrobustness/omit_jump,A,BTC\nrobustness/omit_jump,B,\n"
        args = ({"original", WEEK}, ["A", "B"])
        self.assertEqual(read_rows(good, *args)[WEEK], ["BTC", ""])
        for bad in (good.replace("rule,", "key,"), good.replace("original,A,", "original,B,"),
                    good.replace("BTC", "ABC"), good.replace("BTC", "BTC "),
                    good.replace("original,A,BTC", "original,A,ETH"), good.replace("original,B,", "original,B"),
                    good.replace("original,B,", "original,B,,"), good.replace("original,A,BTC\n", ""),
                    good.replace("original,B,\n", ""), good + "original,C,\n", good + "\n",
                    good.replace("original,B,", "shadow,B,"), good.replace("original,A,", "original,,"),
                    good.replace("robustness/omit_jump,B,", "robustness/omit_jump,B,SOL")):
            with self.assertRaises(ValueError):
                read_rows(bad, *args)


def verify_ballots(index):
    by_time = defaultdict(dict)
    for source in RAW.values():
        with source.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                if row["rule"] == WEEK or row["rule"].startswith("ideas/"):
                    by_time[row["decision_utc"]][row["rule"]] = row["symbol"]
    assert by_time.keys() == index.keys()
    for t, ballot in by_time.items():
        assert len(ballot) == 9 and ballot[WEEK] == index[t]["weekly"]
        tally = {s: list(ballot.values()).count(s) for s in TICKERS}
        peak = max(tally.values())
        agreed = [s for s, count in tally.items() if count >= 2 and count == peak]
        assert index[t]["plurality"] == (agreed[0] if len(agreed) == 1 else "")
        assert index[t]["confirmed"] == (ballot[WEEK] if tally.get(ballot[WEEK], 0) > 1 else "")
    return len(by_time) * 2


def key(row):
    return row["period"], row["strategy"], int(row["micro"])


def main():
    if not __debug__:
        raise RuntimeError("assertions required")
    tests = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(InputTests))
    assert tests.wasSuccessful()
    index = frozen()
    verified = verify_ballots(index)
    receipt = json.loads((HERE / "Receipt.json").read_bytes())
    first = json.loads((HERE / "FirstFailure.json").read_bytes())
    assert all(digest(HERE / file) == sha for file, sha in first["first_run_sha256"].items())
    assert digest(HERE / "settle.py") == receipt["settlement_sha256"]
    for name, info in receipt["outputs"].items():
        assert digest(HERE / name) == info["sha256"]
        controls = [dict(row, strategy="weekly") for row in read(OLD / name) if row["strategy"] == "usual"]
        assert controls == [row for row in read(HERE / name) if row["strategy"] == "weekly"]
    accounts = {key(row): row for row in read(HERE / "Accounts.csv")}
    ledger = defaultdict(list)
    for sale in read(HERE / "Sales.csv"):
        ledger[key(sale)].append(sale)
    assert set(ledger) == set(accounts) == {(p, s, f) for p in r.PERIODS for s in STRATEGIES for f in r.FEES}
    rules, tape = r.get_inputs()
    new_sales = 0
    for k, row in accounts.items():
        p, strategy, micro = k
        if strategy != "weekly":
            start, end = r.PERIODS[p]
            picks = [index[r.stamp(p, d)][strategy] for d in range(start, end, 6)]
            events, skips = c.settle(picks, start, end, rules, tape[p], D(micro) / 1000000)
            assert not skips["unresolved"] and not skips["missing_entry"]
            for t, exported in zip(events, ledger[k], strict=True):
                replayed = r.sale_row(p, strategy, micro, t)
                assert {key: str(c.prepared(val)) for key, val in replayed.items()} == exported
            new_sales += len(events)
        peak = balance = D(8)
        drop = best = D(0)
        net = Counter()
        for t in ledger[k]:
            assert t["symbol"] == index[t["decision"]][strategy]
            delta = D(t["credit"]) - D(t["debit"])
            balance += delta
            assert delta == D(t["net"]) and balance == D(t["settled"])
            peak = max(peak, balance)
            drop = max(drop, peak - balance)
            best = max(best, delta)
            net[t["symbol"]] += delta
        assert int(row["sales"]) == len(ledger[k])
        assert D(row["cash"]) == balance and D(row["drawdown"]) == drop
        assert D(row["no_best"]) == balance - best and D(row["no_asset"]) == balance - max([D(0), *net.values()])
        assert row["usual"] == accounts[p, "weekly", micro]["cash"]
        assert row["passive"] == accounts[p, "weekly", micro]["passive"]
        original = {(s["decision"], s["symbol"]) for s in ledger[p, "weekly", micro]}
        purchases = {(s["decision"], s["symbol"]) for s in ledger[k]}
        assert int(row["new_entries"]) == len(purchases.difference(original))
    audit = dict(constructed_test_groups=tests.testsRun, malformed_lists_rejected=14,
                 derived_decisions_matched=verified, all_accounts_reconciled=len(accounts),
                 new_sales_reconciled=new_sales, control_sales_reused=receipt["control_sales_reused"],
                 unchanged_original_exports=True, audit_sha256=digest(HERE / "checks.py"),
                 receipt_sha256=digest(HERE / "Receipt.json"))
    (HERE / "Audit.json").write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(audit, indent=2))


if __name__ == "__main__":
    main()
