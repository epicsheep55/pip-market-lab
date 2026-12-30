"""Python 3.12 -B -I -S test_audit.py. Static checks only, no browser."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import json
import unittest


a = run_path(str(Path(__file__).with_name("audit.py")))
html = (a["_ROOT"] / "outputs/Pip-Strategies/Roadmap.html").read_bytes().decode("utf-8")
model = json.JSONDecoder().raw_decode(html.split("const model=", 1)[1])[0]


class ProgressTests(unittest.TestCase):
    def test_counts_percentages_and_owner(self):
        r = a["proof"](model, html)
        self.assertEqual(json.loads(json.dumps(r, allow_nan=False)), r)
        self.assertEqual([(s["done"], s["total"], s["percent"]) for s in r["steps"]],
                         [(1, 4, 25), (0, 1, 0), (0, 1, 0), (0, 100, 0),
                          (0, 4, 0), (None, None, None)])
        self.assertEqual(r["verified_trades"], 0)
        self.assertEqual(r["historical_meters"], 158)
        self.assertTrue(r["issues"])

    def test_no_historical_pass_can_supply_fresh_credit(self):
        self.assertEqual(model["history"]["daily"]["full"]["counts"]["cash"], 4)
        self.assertEqual(model["history"]["0"]["full"]["counts"]["cash"], 26)
        for ix, value in ((0, 2), (1, 1), (2, 1), (3, 26), (4, 4), (5, 1)):
            changed = deepcopy(model)
            changed["steps"][ix]["gone"] = value
            with self.subTest(step=ix+1), self.assertRaises(ValueError):
                a["proof"](changed, html)

    def test_wrong_denominator_hidden_owner_and_boolean(self):
        for ix, key, value in ((0, "n", 6), (0, "gone", True), (1, "n", 4),
                               (3, "n", 36), (4, "n", 100), (5, "n", 1)):
            changed = deepcopy(model)
            changed["steps"][ix][key] = value
            with self.subTest(step=ix+1), self.assertRaises(ValueError):
                a["proof"](changed, html)

    def test_historical_percentages_use_comparable_cases(self):
        summary = model["history"]["0"]
        self.assertEqual(a["_pct"](summary["full"]["counts"]["cash"], 36), 72.2)
        self.assertEqual(a["_pct"](summary["full"]["counts"]["extra"], 18), 72.2)
        self.assertEqual(a["_pct"](summary["restart"]["counts"]["control"], 32), 78.1)
        self.assertEqual(a["_pct"](summary["restart"]["counts"]["cash"], 36), 2.8)
        for change in ({"daily_cases": 36}, {"cases": 18}):
            changed = deepcopy(model["history"])
            changed["0"]["full"].update(change)
            with self.assertRaises(ValueError):
                a["_history"](changed)
        changed = deepcopy(model["history"])
        changed["daily"]["full"]["counts"]["extra"] = 3
        with self.assertRaises(ValueError):
            a["_history"](changed)

    def test_formula_or_meter_change_withheld(self):
        for fragment in ('max="100" aria-labelledby="ratio"', "get('track').hidden=!s.n",
                         "const pc=100*s.gone/s.n", "get('bar').value=pc", "t.cases/2:key",
                         "const n=100*a/b", "+n.toFixed(1)"):
            with self.subTest(formula=fragment), self.assertRaises(ValueError):
                a["_render"](html.replace(fragment, ""))
        with self.assertRaises(ValueError):
            a["proof"](model, html + " ")

    def test_no_unsupported_fraction(self):
        for n, d in ((0, 0), (1, None), (2, 1), (-1, 4), (True, 1), (0, 1.0)):
            with self.assertRaises(ValueError):
                a["_pct"](n, d)


if __name__ == "__main__":
    unittest.main()
