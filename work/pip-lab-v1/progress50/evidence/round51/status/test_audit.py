"""In-memory controls for the two sealed QA receipts and link destinations."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest


a = run_path(str(Path(__file__).resolve().with_name("audit.py")))
get = a["_read"]
html = get(a["PAGE"])
model = a["_model"](html)
reader = get(a["READER"])
template = get(a["TEMPLATE"])
draft, installed, release = (json.loads(get(a[k])) for k in ("DRAFT","INSTALLED","PROOF"))


class AuditTests(unittest.TestCase):
    def test_installed_and_draft(self):
        evidence = a["proof"](model, html)
        self.assertEqual(json.loads(json.dumps(evidence)), evidence)
        self.assertEqual(evidence["links"], dict(keys=22, unique=20, manifest_pins=18,
                                                 mutable_unopened=["PLAN.md","TASKS.md"]))
        matrix = evidence["matrix"]
        self.assertEqual([matrix[k] for k in ("coverage","selections","checks","joins","periods",
                                              "segments","charges")], [84,88,696,88,220,140,154])
        self.assertEqual(matrix["unique_rule_windows"], 22)
        self.assertEqual(matrix["unique_period_rows"], 55)
        self.assertIn([900,890], matrix["dimensions"])
        self.assertIn([901,1024], matrix["dimensions"])

    def test_receipt_relabel(self):
        with self.assertRaises(ValueError):
            a["_matrix"](model, reader, installed, draft, release)

    def test_mismatched_receipts(self):
        for key in ("reader","joins","periods","widths"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                a["_matrix"](model, reader, dict(draft, **{key:None}), installed, release)

    def test_equal_but_false_totals(self):
        for key in ("joins","periods","selections","coverage","checks","segments","charges"):
            changed = {key:installed[key]+1}
            with self.subTest(key=key), self.assertRaises(ValueError):
                a["_matrix"](model,reader,dict(draft,**changed),dict(installed,**changed),release)

    def test_misplaced_new_destinations(self):
        for key in ("audit","hist47","hist43","owners","hist0","revisit"):
            changed = deepcopy(model)
            changed["links"][key] = changed["links"]["proof"]
            with self.subTest(key=key), self.assertRaises(ValueError):
                a["_links"](changed, template, release)

    def test_missing_key(self):
        changed = deepcopy(model)
        del changed["links"]["audit"]
        with self.assertRaises(ValueError):
            a["_links"](changed, template, release)

    def test_changed_draft_target(self):
        with self.assertRaises(ValueError):
            a["_links"](model, template, dict(release, preview=release["page"]))

    def test_wrong_join_even_when_total_unchanged(self):
        changed = deepcopy(model)
        group = changed["cross"]["0"]["full"]
        group["sale_only"] += 1
        group["month_only"] -= 1
        with self.assertRaises(ValueError):
            a["_matrix"](changed, reader, draft, installed, release)

    def test_period_overflow(self):
        changed = deepcopy(model)
        block = changed["periods"]["47"]["restart"]["bars"][0]
        block["loss"] = block["total"] + 1
        with self.assertRaises(ValueError):
            a["_matrix"](changed, reader, draft, installed, release)

    def test_one_bar_cannot_replace_four(self):
        changed = deepcopy(model)
        changed["periods"]["47"]["full"] = changed["periods"]["47"]["restart"]
        with self.assertRaises(ValueError):
            a["_matrix"](changed, reader, draft, installed, release)


if __name__ == "__main__":
    unittest.main()
