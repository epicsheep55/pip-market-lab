"""Settlement tests. Alter only copies returned by the frozen input loader."""
import json
from pathlib import Path
from runpy import run_path
import unittest


HERE = Path(__file__).resolve().parent
proof = run_path(str(HERE / "audit.py"))["proof"]
SALES, REVIEWS, ACCOUNTS, AGREEMENT = run_path(str(HERE.parent / "inputs.py"))["load"]()


def changed(table, index, **fields):
    rows = table.copy()
    rows[index] = dict(rows[index], **fields)
    return rows


class Settlement(unittest.TestCase):
    def reject(self, sales=SALES, reviews=REVIEWS, accounts=ACCOUNTS, agreement=AGREEMENT):
        with self.assertRaises(ValueError):
            proof(sales, reviews, accounts, agreement)

    def test_all_histories_preserved(self):
        answer = proof(SALES, REVIEWS, ACCOUNTS, AGREEMENT)
        self.assertEqual(json.loads(json.dumps(answer)), answer)
        self.assertEqual((answer["accounts"], answer["sales"]), (8, 420))
        self.assertEqual((answer["missing"], answer["unresolved"]), (0, 0))
        self.assertEqual([r["sales"] for r in answer["checks"]], [91, 91, 89, 89, 14, 14, 16, 16])
        for result, a in zip(answer["checks"], ACCOUNTS):
            self.assertEqual(result["cash"], a["remaining_cash"])
            for k in ("window", "feed", "micro"):
                self.assertEqual(result[k], a[k])

    def test_units_prices_and_flows(self):
        for field in ("units", "debit", "credit", "buy", "sell"):
            for value in ("0", "-1", "NaN", "", True, SALES[0][field] + "00001"):
                with self.subTest(field=field, value=value):
                    self.reject(sales=changed(SALES, 0, **{field: value}))

    def test_changing_both_flows_keeps_net_but_breaks_fees(self):
        self.reject(sales=changed(SALES, 0, debit="0.619984447083", credit="0.611363353672"))
        i = next(i for i, r in enumerate(SALES) if r["micro"] == "200")
        self.reject(sales=changed(SALES, i, credit=SALES[i]["credit"] + "1"))

    def test_cash_path_and_cap(self):
        for field, bad in (("net", "0"), ("settled", "8"), ("gross", "0.05"), ("cap", "0.63"),
                           ("reason", "missing"), ("exit", SALES[1]["decision"])):
            with self.subTest(field=field):
                self.reject(sales=changed(SALES, 0, **{field: bad}))
        self.reject(sales=SALES[1:2] + SALES[:1] + SALES[2:])

    def test_refusals_do_not_become_sales(self):
        bought = next(i for i, r in enumerate(REVIEWS) if r["status"] == "bought")
        refused = next(i for i, r in enumerate(REVIEWS) if r["status"] == "close")
        reviews = changed(REVIEWS, bought, status="close")
        self.reject(reviews=changed(reviews, refused, status="bought"))
        self.reject(reviews=changed(REVIEWS, bought, symbol=""))
        self.reject(reviews=changed(REVIEWS, bought, status="missing"))

    def test_account_identity_and_results(self):
        for field in ("cash", "remaining_cash", "cost", "gross", "positive", "stops",
                      "sales", "drawdown", "refused_close", "refused_open"):
            with self.subTest(field=field):
                self.reject(accounts=changed(ACCOUNTS, 0, **{field: "999"}))
        self.reject(accounts=ACCOUNTS[1:2] + ACCOUNTS[1:])
        self.reject(sales=SALES[:-1])
        self.reject(reviews=REVIEWS[:-1])

    def test_missing_or_unresolved_blocks_reporting(self):
        for field in ("unresolved", "missing"):
            self.reject(agreement=dict(AGREEMENT, **{field: 1}))
            self.reject(agreement=dict(AGREEMENT, **{field: False}))
            self.reject(accounts=changed(ACCOUNTS, 0, **{field: "1"}))
        self.reject(accounts=changed(ACCOUNTS, 0, outstanding_debit="0.000000000001"))
        self.reject(accounts=changed(ACCOUNTS, 0, problem="no exit"))
        self.reject(agreement=dict(AGREEMENT, verified=dict(AGREEMENT["verified"], Sales=419)))


if __name__ == "__main__":
    unittest.main()
