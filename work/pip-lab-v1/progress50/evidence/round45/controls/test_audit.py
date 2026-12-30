"""Static tests of the pinned historical model. No browser or scoring calls."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import unittest
from unittest.mock import patch


spec = spec_from_file_location("round45_controls", Path(__file__).with_name("audit.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


class Counts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (Path(__file__).resolve().parents[6] / "outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if sha256(raw).hexdigest() != "1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124":
            raise ValueError("Different edition of the historical page")
        cls.html = raw.decode("utf-8")
        cls.original = json.JSONDecoder().raw_decode(cls.html.split("const model=", 1)[1])[0]

    def setUp(self):
        self.model = deepcopy(self.original)

    def test_nine_and_six_and_daily(self):
        result = audit.proof(self.model, self.html)
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertEqual(result["counts"]["full"]["cash"], 26)
        self.assertEqual(result["counts"]["restart"]["cash"], 1)
        self.assertEqual(result["denominators"]["control"], 32)
        self.assertEqual(result["denominators"]["extra"], 18)
        self.assertEqual(result["denominators"]["sales"], 36)
        self.assertEqual(result["earlier_counts_checked"], 6*7*2)
        self.assertEqual(result["daily_counts_checked"], 6*2)
        self.assertEqual(result["historical_credit"], 0)

    def test_wrong_original_counts(self):
        for name in ("25", "27", "29", "31", "35", "37", "daily"):
            for span in ("full", "restart"):
                m = deepcopy(self.original)
                m["history"][name][span]["counts"]["passive"] += 1
                with self.subTest(name=name, span=span), self.assertRaises(ValueError):
                    audit.proof(m, self.html)

    def test_wrong_sum_or_extra(self):
        self.model["history"]["0"]["restart"]["counts"]["extra"] = 1
        with self.assertRaises(ValueError):
            audit.proof(self.model, self.html)

    def test_skip_even_a_zero_self_comparison(self):
        self.model["history"]["daily"]["full"]["counts"]["control"] = 0
        with self.assertRaises(ValueError):
            audit.proof(self.model, self.html)

    def test_daily_denominator_excludes_self(self):
        self.model["history"]["0"]["full"]["daily_cases"] = 36
        with self.assertRaises(ValueError):
            audit.proof(self.model, self.html)

    def test_historical_success_cannot_advance_progress(self):
        for i in (1, 2, 3, 4):
            self.model = deepcopy(self.original)
            self.model["steps"][i]["gone"] = 1
            with self.subTest(step=i), self.assertRaises(ValueError):
                audit.proof(self.model, self.html)

    def test_damaged_denominator_logic(self):
        altered = self.html.replace("t.cases/2", "t.cases")
        with self.assertRaises(ValueError):
            audit.proof(self.model, altered)

    def test_unrelated_table_has_no_effect(self):
        data = audit._read()
        data["ops/Ninth.md"] = "| unrelated | 23 | 9 |\n" + data["ops/Ninth.md"]
        self.assertEqual(audit._expected(data)["0"]["full"]["cases"], 36)

    def test_wrong_previous_daily_tally(self):
        data = audit._read()
        data["evidence/round41/Review.md"] = data["evidence/round41/Review.md"].replace(
            "| Ended above $8 | 4/4 |", "| Ended above $8 | 3/4 |")
        with self.assertRaises(ValueError):
            audit._expected(data)

    def test_reject_changed_source(self):
        with patch.object(Path, "read_bytes", return_value=b"changed"), self.assertRaises(ValueError):
            audit.proof(self.model, self.html)


if __name__ == "__main__":
    unittest.main()
