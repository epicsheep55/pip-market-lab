"""In-memory challenges for the historical count. No files are altered."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


module = run_path(str(Path(__file__).with_name("facts.py")))
compare = module["_compare"]
tables = module["_tables"]
receipt, accounts, sales = (module[k] for k in ("RECEIPT", "ACCOUNTS", "SALES"))


def pins(blobs):
    return {name: sha256(data).hexdigest() for name, data in blobs.items()}


class OverlapTests(TestCase):
    def setUp(self):
        self.accounts = [dict(window=w, sales="1", missing="0", unresolved="0") for w in ("full", "restart")]
        self.trades = [dict(window=w, decision="2026-09-01T00:00Z", symbol="AAA", units="1",
                            entry="2026-09-01T01:00Z", exit="2026-09-02T01:00Z") for w in ("full", "restart")]

    def test_same_sale_two_ledgers(self):
        result = compare(self.accounts, self.trades)
        self.assertEqual(result["summed_sales"], 2)
        self.assertEqual(result["distinct_decision_symbol"], 1)
        self.assertEqual(result["shared_entry_exit_units"], 1)
        self.assertEqual(result["fresh_trades"], 0)
        self.assertEqual(json.loads(json.dumps(result)), result)

    def test_different_date_or_asset_never_collapses(self):
        for diff in ({"symbol": "BBB"}, {"decision": "2026-08-31T18:00Z"}):
            result = compare(self.accounts, [self.trades[0], self.trades[1] | diff])
            self.assertEqual(result["shared_decision_symbol"], 0)
            self.assertEqual(result["restart_only"], 1)
            self.assertIsNone(result["example"])

    def test_different_exit_or_lot_preserves_partial_match(self):
        for diff in ({"units": "2"}, {"exit": "2026-09-02T00:00Z"}, {"entry": "2026-09-01T02:00Z"}):
            result = compare(self.accounts, [self.trades[0], self.trades[1] | diff])
            self.assertEqual(result["shared_decision_symbol"], 1)
            self.assertEqual(result["shared_entry_exit_units"], 0)

    def test_missing_and_duplicate_ledgers_rejected(self):
        for bad in (self.trades[:1], self.trades + self.trades[:1]):
            with self.assertRaises(ValueError):
                compare(self.accounts, bad)
        for bad in (self.accounts[:1], self.accounts * 2, [self.accounts[0] | {"missing": "1"}, self.accounts[1]]):
            with self.assertRaises(ValueError):
                compare(bad, self.trades)

    def test_source_and_receipt_tampering(self):
        csv_data = b"signal,execution,mode,micro\nkucoin,kucoin,daily,0\nkucoin,kucoin,daily,200\n"
        blobs = {accounts: csv_data, sales: csv_data}
        meta = dict(missing=0, unresolved=0, failures=[], rows={"Sales.csv": 2, "Accounts.csv": 2},
                    outputs={Path(name).name: pin for name, pin in pins(blobs).items()})
        blobs[receipt] = json.dumps(meta).encode()
        saved = pins(blobs)
        self.assertEqual([len(table) for table in tables(blobs, saved)], [1, 1])
        for name in blobs:
            bad = blobs | {name: blobs[name] + b" "}
            with self.assertRaisesRegex(ValueError, "source changed"):
                tables(bad, saved)
            if name != receipt:
                with self.assertRaisesRegex(ValueError, "receipt does not cover"):
                    tables(bad, pins(bad))
        meta["rows"]["Sales.csv"] += 1
        blobs[receipt] = json.dumps(meta).encode()
        with self.assertRaisesRegex(ValueError, "table length"):
            tables(blobs, pins(blobs))


if __name__ == "__main__":
    main()
