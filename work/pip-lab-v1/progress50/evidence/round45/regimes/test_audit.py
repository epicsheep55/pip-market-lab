"""Static checks using the approved page and allowed signed-off summaries only."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest


ROOT = Path(__file__).resolve().parents[6]
PAGE = "1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124"
audit = run_path(str(Path(__file__).with_name("audit.py")))


class ReferenceCost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (ROOT / "outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if sha256(raw).hexdigest() != PAGE:
            raise ValueError("Approved roadmap changed")
        cls.html = raw.decode("utf-8")
        cls.model = json.JSONDecoder().raw_decode(cls.html.split("const model=", 1)[1])[0]
        cls.report = audit["proof"](cls.model, cls.html)

    def test_allowlist(self):
        seal = json.loads((ROOT / "work/pip-lab-v1/progress50/steps/Proof-1f6c84e55ab7.json").read_bytes())
        self.assertEqual(seal["page"], PAGE)
        for key, expected in audit["SOURCES"].items():
            self.assertEqual(seal["source"][key], expected)

    def test_reference_and_fee_are_separate(self):
        self.assertEqual(self.report["issues"], [])
        self.assertEqual(self.report["result"], "arithmetic verified")
        self.assertEqual(self.report["default"], dict(required_95=535000, gap_95=52705,
                                                       restore=560000, gap_restore=77705))
        self.assertEqual(self.report["zero_fee"], dict(required_95=475000, gap_95=-7295,
                                                        restore=500000, gap_restore=17705))

    def test_exact_units(self):
        self.assertEqual(Decimal(482295) / 10000, Decimal("48.2295"))
        self.assertEqual(Decimal(482295) / 1000000, Decimal("0.482295"))
        self.assertEqual(Decimal(30000) / 10000, Decimal("3"))
        self.assertEqual(Decimal(3647) / 10000, Decimal("0.3647"))

    def test_edge_of_equal_per_side_allowance(self):
        amounts = audit["_amounts"]
        self.assertEqual(amounts(500000, 482295, 3647)["gap_95"], -1)
        self.assertEqual(amounts(500000, 482295, 3648)["gap_95"], 1)
        self.assertEqual(self.report["max_equal_allowance_per_side"], 3647)
        self.assertEqual(self.report["first_failing_equal_allowance"], 3648)

    def test_whole_static_slider_range(self):
        # Independent check in units remaining after both allowances.
        passes, recovers = 0, 0
        for side in range(30001):
            result = audit["_amounts"](500000, 482295, side)
            remainder = 482295 - side - side
            self.assertEqual(result["gap_95"], 475000 - remainder)
            self.assertEqual(result["gap_restore"], 500000 - remainder)
            passes += result["gap_95"] <= 0
            recovers += result["gap_restore"] <= 0
        self.assertEqual((passes, recovers), (3648, 0))

    def test_every_fixed_amount_is_bound(self):
        for key in self.model["funnel"]["fee_test"]:
            model = deepcopy(self.model)
            model["funnel"]["fee_test"][key] = None
            with self.subTest(key=key):
                self.assertTrue(audit["proof"](model, self.html)["issues"])

    def test_unit_and_two_leg_substitutions(self):
        for before, after in (("x/1e4", "x/1e6"), ("+2*a", "+a"),
                              ('data-fee="3647"', 'data-fee="3648"')):
            with self.subTest(before=before):
                self.assertTrue(audit["proof"](self.model, self.html.replace(before, after))["issues"])

    def test_literal_wording_options(self):
        original_lines = {item["original"] for item in self.report["wording_fixes"]}
        self.assertEqual(len(original_lines), 2)
        for original in original_lines:
            self.assertEqual(self.html.count(original), 1)


if __name__ == "__main__":
    unittest.main()
