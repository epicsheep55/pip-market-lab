"""PIP-405 static tests on the approved published output only."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import json
import unittest


a = run_path(str(Path(__file__).with_name("audit.py")))
html = (a["_ROOT"] / "outputs/Pip-Strategies/Roadmap.html").read_bytes().decode("utf-8")
model = json.JSONDecoder().raw_decode(html.split("const model=", 1)[1])[0]


class OutcomeTests(unittest.TestCase):
    def test_changed_views_and_counts(self):
        result = a["proof"](model, html)
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual(result["checked"], dict(criteria=174, overlaps=22, periods=55))
        self.assertEqual(result["step_percentages"], [25, 0, 0, 0, 0, None])
        self.assertEqual(a["_pct"](model["cross"]["0"]["full"]["both"], 40), 60)
        self.assertEqual(a["_pct"](model["history"]["0"]["restart"]["counts"]["cash"], 40), 12.5)
        self.assertEqual(a["_pct"](model["history"]["0"]["restart"]["counts"]["control"], 36), 80.6)
        self.assertEqual(a["_pct"](model["history"]["0"]["restart"]["counts"]["extra"], 20), 10)
        self.assertEqual(a["_pct"](model["cross"]["47"]["full"]["both"], 4), 75)

    def test_shifted_step_or_fresh_credit(self):
        for i, field, value in ((0, "n", 5), (1, "gone", 1), (3, "gone", 96),
                                (4, "what", "Already passed"), (5, "n", 100)):
            changed = deepcopy(model)
            changed["steps"][i][field] = value
            with self.subTest(step=i+1), self.assertRaises(ValueError):
                a["proof"](changed, html)

    def test_changed_denominators_or_overlap_bins(self):
        for key, rule, period, field, value in (
                ("history", "0", "full", "daily_cases", 40),
                ("history", "0", "restart", "cases", 36),
                ("cross", "0", "full", "n", 36),
                ("cross", "47", "full", "month_only", 2),
                ("cross", "0", "restart", "neither", 0),
                ("cross", "daily", "restart", "both", False)):
            changed = deepcopy(model)
            changed[key][rule][period][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                a["_views"](changed)

    def test_inconsistent_period_sign_or_count(self):
        for key, value in (("gain", 5), ("loss", 0), ("minimum", "0.01"), ("total", 40)):
            changed = deepcopy(model)
            changed["periods"]["47"]["full"]["bars"][1][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                a["_views"](changed)

    def test_data_tamper_preserving_valid_ranges(self):
        changed = deepcopy(model)
        changed["cross"]["0"]["full"]["free"] += 1
        with self.assertRaises(ValueError):
            a["proof"](changed, html)

    def test_printed_formula_and_wording_changes(self):
        for needle in ("t.cases/2:key", "s.gain+' / '+s.total", "100*n/total",
                       "percent(v.both)", "Five of 40 finished ahead.", "All 96 sales already appear"):
            with self.subTest(needle=needle), self.assertRaises(ValueError):
                a["_labels"](html.replace(needle, ""))
        with self.assertRaises(ValueError):
            a["proof"](model, html + " ")


if __name__ == "__main__":
    unittest.main()
