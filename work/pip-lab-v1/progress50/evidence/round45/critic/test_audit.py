"""Tamper tests for the pinned warning language and monthly subtraction."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest

reader = run_path(str(Path(__file__).with_name("audit.py")))
proof = reader["proof"]
ROOT = reader["ROOT"]
PIN = "1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124"


class IndependentWarnings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        published = (ROOT / "outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if sha256(published).hexdigest() != PIN:
            raise ValueError("Unknown roadmap version")
        cls.html = published.decode("utf-8-sig")
        cls.model = json.JSONDecoder().raw_decode(cls.html.split("const model=",1)[1])[0]

    def test_authorized_sources(self):
        manifest = json.loads((ROOT/reader["PREFIX"]/"steps/Proof-1f6c84e55ab7.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(manifest["page"],PIN)
        for name,digest in reader["SOURCES"].items():
            self.assertEqual(manifest["source"][name],digest)

    def test_numbers_and_qualifications(self):
        actual = proof(self.model,self.html)
        self.assertEqual(len(actual["issues"]),3)
        self.assertEqual(actual["result"]["full"],dict(cases=36,profitable=26,after_month=23,after_sale=23,
                         no_profitable_month=0,both=21,different_verdict=4,daily_led=32))
        self.assertEqual(actual["result"]["restart"],dict(cases=36,profitable=1,after_month=0,after_sale=0,
                         no_profitable_month=22,both=0,different_verdict=0,daily_led=7))
        json.dumps(actual,allow_nan=False)

    def test_reject_tampered_counts_and_ranges(self):
        for rule in self.model["history"]:
            for period in ("full","restart"):
                changed = deepcopy(self.model)
                changed["history"][rule][period]["counts"]["no_month"] += 1
                with self.subTest(rule=rule,period=period), self.assertRaises(ValueError):
                    proof(changed,self.html)
        for field in ("cash","no_month","no_asset","no_best"):
            changed = deepcopy(self.model)
            changed["history"]["0"]["full"]["ranges"][field][1] = "9.99"
            with self.subTest(field=field), self.assertRaises(ValueError):
                proof(changed,self.html)

    def test_reject_misleading_edits(self):
        for part in ("The short period repeats dates from the long one.",
                     "cannot predict profits","Historical order minimums are unverified.",
                     "leave other sales unchanged","All 26 fell below $8 without ZEC.",
                     "All four daily restarts lost money before costs.",
                     "Every restart beat the daily rule and still lost money.",
                     "The same prices with extra costs left $7.9964."):
            with self.subTest(part=part), self.assertRaises(ValueError):
                proof(self.model,self.html.replace(part,""))
        for index in (1,4):
            changed = deepcopy(self.model)
            changed["steps"][index]["observation"] = "Unsupported conclusion"
            with self.subTest(index=index), self.assertRaises(ValueError):
                proof(changed,self.html)


if __name__ == "__main__":
    unittest.main()
