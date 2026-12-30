from importlib.util import module_from_spec, spec_from_file_location
from itertools import product
from pathlib import Path
import json
import unittest

spec = spec_from_file_location("audit", Path(__file__).with_name("module.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)
KEY = ("restart", "kucoin", "0")


def sale(micro):
    return dict(decision="2026-08-01T00:00Z", entry="2026-08-01T01:00Z", symbol="A",
                units="2" if micro == "0" else "1", buy="101", debit="202",
                c2="90", c1="100", o0="98", c0="102", o1="101",
                marks={h: {"horizon": str(h)} for h in (1, 4, 12, 24)})


def fixture():
    return {k: [sale(k[2])] for k in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}


class Consistency(unittest.TestCase):
    def test_one_percentage_point(self):
        r = json.loads(json.dumps(audit.analyze(fixture())))
        self.assertEqual((r["rows"], r["unique"], r["distinct"], r["fresh"]), (8, 2, 1, 0))
        self.assertEqual((r["repeated_lots"], r["repeated_delays"]), (4, 6))
        self.assertEqual(r["sign_changes"], [])
        for s in r["across_fees"]:
            self.assertEqual((s["mean_0_bps"], s["mean_200_bps"], s["common_mean_bps"],
                              s["changed_units"]), (100, 100, 100, 1))
            self.assertIsNone(s["zec"]["common_mean_bps"])

    def test_one_exclusion_flips_sign(self):
        cases = fixture()
        cases["full", "kucoin", "0"].append(dict(sale("0"), decision="2026-06-01T00:00Z",
                                                   entry="2026-06-01T01:00Z", o1="95"))
        r = audit.analyze(cases)
        self.assertEqual(r["across_fees"][0]["mean_0_bps"], -200)
        self.assertEqual([x["group"] for x in r["sign_changes"]], ["all", "other"])

    def test_price_mismatch(self):
        for field in ("c2", "c1", "o0", "c0", "o1"):
            data = fixture()
            data[KEY][0][field] = "103"
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "timing prices"):
                audit.analyze(data)

    def test_two_feeds_can_differ(self):
        data = fixture()
        for (w, f, m), rows in data.items():
            if f == "binance":
                rows[0]["o1"] = "99"
        result = audit.analyze(data)
        self.assertEqual(result["across_fees"][1]["common_mean_bps"], -100)

    def test_marks_preserved(self):
        data = fixture()
        data[KEY][0]["marks"][4]["exit"] = "different"
        with self.assertRaisesRegex(ValueError, "frozen marks"):
            audit.analyze(data)

    def test_off_clock(self):
        data = fixture()
        data[KEY][0]["entry"] = "2026-08-01T02:00Z"
        with self.assertRaisesRegex(ValueError, "entry hour"):
            audit.analyze(data)

    def test_repeated_decision(self):
        data = fixture()
        data[KEY] *= 2
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            audit.analyze(data)

    def test_missing_input(self):
        data = fixture()
        data[KEY][0]["o0"] = "NaN"
        with self.assertRaises(ValueError):
            audit.analyze(data)


if __name__ == "__main__":
    unittest.main()
