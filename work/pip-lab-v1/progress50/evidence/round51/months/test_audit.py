"""PIP-405. Static published periods and isolated counterexamples."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest

a = run_path(str(Path(__file__).with_name("audit.py")))


class PeriodsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = a["ROOT"]
        manifest = json.loads((root / a["BASE"] / "steps/Proof-38504e8bc032.json").read_bytes())
        page = (root / "outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if not sha256(page).hexdigest() == manifest["page"] == a["PAGE"]:
            raise ValueError("Unapproved roadmap")
        if any(manifest["source"].get(name) != pin for name, pin in a["SOURCES"].items()):
            raise ValueError("Unapproved period source")
        cls.html = page.decode("utf-8")
        cls.model = json.JSONDecoder().raw_decode(cls.html.split("const model=", 1)[1])[0]

    def setUp(self):
        self.data = a["_read"]()

    def test_published_periods(self):
        report = a["proof"](self.model, self.html)
        self.assertEqual(report["continuing_gains"], [34, 21, 32, 5])
        self.assertEqual(report["restart_gains"], 5)
        self.assertEqual(report["gained_all_four"], 0)
        self.assertEqual(report["different_final_nets"], {"25": 4, "31": 4, "43": 4})
        self.assertEqual(report["prior_cases_entering_august_with_lot"], 4)
        self.assertEqual(len(report["issues"]), 1)

    def test_new_rule_matches_per_feed_and_fee(self):
        cells, earlier = a["_cells"](self.data)
        self.assertEqual((len(cells), len(earlier)), (200, 180))
        for f, fee in a["TERMS"]:
            self.assertEqual(cells["47",f,fee,"D"], cells["47",f,fee,"R"])
            self.assertGreater(cells["47",f,fee,"D"], 0)
            self.assertLess(cells["47",f,fee,"B"], 0)

    def test_invalid_calendar_or_case(self):
        for edit in (dict(start="2025-08-02"), dict(days="121"), dict(end_exclusive="2025-11-30"),
                     dict(micro="200"), dict(feed="wrong"), dict(settled_open="7"), dict(free_change="0")):
            changed = deepcopy(self.data)
            changed["Blocks.csv"][0].update(edit)
            with self.subTest(edit=edit), self.assertRaises(ValueError):
                a["_cells"](changed)

    def test_duplicate_or_missing_blocks(self):
        rows = self.data["Blocks.csv"]
        for variant in (rows[:-1], rows + [rows[-1]]):
            with self.assertRaises(ValueError):
                a["_cells"](dict(self.data, **{"Blocks.csv": variant}))

    def test_new_rule_summary_tamper(self):
        self.data["Eleventh.json"]["new_rule"]["full|kucoin|0"]["blocks"][0] = "0"
        with self.assertRaises(ValueError):
            a["_cells"](self.data)

    def test_unbalanced_carry(self):
        row = next(r for r in self.data["Blocks.csv"] if r["rule"] == "r43" and r["block"] == "D")
        row["outstanding_in"] = "0"
        with self.assertRaises(ValueError):
            a["_cells"](self.data)

    def test_view_and_selector_tamper(self):
        changed = deepcopy(self.model)
        changed["periods"]["47"]["full"]["bars"][1]["gain"] = 4
        with self.assertRaises(ValueError):
            a["_check"](changed, self.html, self.data)
        for old, new in (("Aug – Nov 2026", "Aug – Dec 2026"), ("#shortcuts:not([hidden])", "#shortcuts"),
                         ("latest?'restart':'full'", "latest?'full':'restart'")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                a["_check"](self.model, self.html.replace(old, new), self.data)

    def test_wrong_page_or_detached_model(self):
        with self.assertRaises(ValueError):
            a["proof"](self.model, self.html+" ")
        with self.assertRaises(ValueError):
            a["proof"](dict(self.model, periods={}), self.html)


if __name__ == "__main__":
    unittest.main()
