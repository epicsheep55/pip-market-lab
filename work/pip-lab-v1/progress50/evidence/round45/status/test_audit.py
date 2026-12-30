"""Static QA challenges using the one approved page and retained source pins."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest


audit = run_path(str(Path(__file__).resolve().with_name("audit.py")))
html = audit["_pinned"](audit["PAGE"])
model = audit["_model"](html)
reader = audit["_pinned"](audit["READER"])
report = json.loads(audit["_pinned"](audit["QA"]))
controls = audit["Controls"](html)


class AuditTests(unittest.TestCase):
    def test_installed_page_and_control_counts(self):
        result = audit["proof"](model, html)
        self.assertEqual(result, json.loads(json.dumps(result)))
        self.assertEqual(result["matrix"], dict(coverage=84, selections=80, checks=632, segments=140,
            charges=154, widths=14, full_history_and_size_widths=[390,1280], fee_values_per_width=8,
            size_combinations=24, size_visits=48))
        self.assertEqual((result["links"]["keys"], result["links"]["destinations"],
                          result["links"]["pinned"], len(result["links"]["unverified"])), (19,18,14,4))

    def test_mismatched_page_or_model(self):
        for other, text in ((model, html+" "), (dict(model, title="changed"), html)):
            with self.assertRaises(ValueError):
                audit["proof"](other, text)

    def test_different_qa_reader_or_page(self):
        for field in ("reader","pin"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit["_matrix"](model, reader, dict(report, **{field:"0"*64}), controls)

    def test_every_saved_count_is_checked(self):
        for field in ("coverage","selections","checks","segments","charges"):
            with self.subTest(field=field), self.assertRaises(ValueError):
                audit["_matrix"](model, reader, dict(report, **{field:report[field]+1}), controls)

    def test_width_missing(self):
        with self.assertRaises(ValueError):
            audit["_matrix"](model, reader, dict(report,widths=report["widths"][:-1]), controls)

    def test_missing_or_duplicate_size(self):
        for sizes in (model["sizes"][1:], model["sizes"][1:] + [model["sizes"][1]]):
            with self.assertRaises(ValueError):
                audit["_matrix"](dict(model,sizes=sizes), reader, report, controls)

    def test_missing_strategy(self):
        with self.assertRaises(ValueError):
            audit["_matrix"](dict(model,order=model["order"][1:]), reader, report, controls)

    def test_no_substitution_of_link_destinations(self):
        for label in model["links"]:
            changed = deepcopy(model)
            changed["links"][label] = "unapproved-placeholder.md"
            with self.subTest(label=label), self.assertRaises(ValueError):
                audit["_links"](changed, html, controls)

    def test_misdirected_or_added_anchor(self):
        for changed in (html.replace("get('owners').href=model.links.owners", "get('owners').href=model.links.work"),
                        html + '<a id="extra">Unexpected</a>'):
            with self.assertRaises(ValueError):
                audit["_links"](model, changed, audit["Controls"](changed))

    def test_misdirected_step_link(self):
        changed = deepcopy(model)
        changed["steps"][2]["link"] = "proof"
        with self.assertRaises(ValueError):
            audit["_links"](changed, html, controls)


if __name__ == "__main__":
    unittest.main()
