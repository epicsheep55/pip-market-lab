"""Test receipt links and daily selection. All mutations stay in memory."""
import json
from pathlib import Path
from runpy import run_path
from unittest import TestCase, main


audit = run_path(str(Path(__file__).with_name("audit.py")))


class ReceiptTests(TestCase):
    def test_original_rows(self):
        result = audit["proof"]()
        self.assertTrue(result["matched"])
        self.assertEqual((result["accounts"], result["reviews"], result["sales"]), (8, 9744, 949))
        self.assertEqual(json.loads(json.dumps(result)), result)
        for name, record in result["cases"].items():
            window, signal, execution, mode, micro = name.split("|")
            self.assertEqual(signal, execution)
            self.assertEqual(mode, "daily")
            self.assertEqual(record["reviews"], 1948 if window == "full" else 488)
            expected = 203 if signal == "kucoin" and micro == "0" else 202
            self.assertEqual(record["sales"], expected if window == "full" else 35)

    def test_altered_receipt_and_file_pins(self):
        data = audit["_load"]()
        first, second = audit["FIRST"], audit["SECOND"]
        for path, subkey, field in ((first+"Agreement.json", None, "primary"),
                                    (first+"Agreement.json", None, "secondary"),
                                    (first+"Receipt.json", "files", "Accounts.csv"),
                                    (second+"Receipt.json", "outputs", "Sales.csv"),
                                    (second+"Frozen.json", "inputs", "source/Plan.md")):
            record = data[path] if not subkey else data[path][subkey]
            saved = record[field]
            record[field] = "0"*64
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit["_links"](data)
            record[field] = saved

    def test_filter_and_duplicate_key(self):
        header = b"window,signal,execution,mode,micro,decision\n"
        x = b"full,binance,binance,daily,0,D\n"
        crossed = b"full,binance,kucoin,daily,0,D\n"
        other = b"full,kucoin,kucoin,continuation,0,D\n"
        select = audit["_selected"]
        chosen = select(header+x+crossed+other, "Reviews", 3)
        self.assertEqual(set(chosen), {("full", "binance", "binance", "daily", "0", "D")})
        with self.assertRaisesRegex(ValueError, "duplicate"):
            select(header+x+x, "Reviews", 2)
        with self.assertRaisesRegex(ValueError, "row count"):
            select(header+x, "Reviews", 2)

    def test_exact_numeric_and_label_match(self):
        original = dict(units="1.0", symbol="AAA")
        compare = audit["_compare"]
        compare(original, dict(units="1", symbol="AAA"), ("units",), ("symbol",))
        for diff in ({"units": "1.000000000000000001"}, {"units": "NaN"}, {"symbol": "BBB"}):
            with self.subTest(change=diff), self.assertRaises(ValueError):
                compare(original, original | diff, ("units",), ("symbol",))


if __name__ == "__main__":
    main()
