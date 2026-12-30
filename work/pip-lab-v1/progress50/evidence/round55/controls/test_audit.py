"""Fictional records created in memory. No saved example or projection is read."""
from copy import deepcopy
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
from runpy import run_path
import unittest
from unittest.mock import patch


spec = spec_from_file_location("controls_55", Path(__file__).with_name("audit.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


class Integrity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.feed = audit._load()
        pins = json.loads(audit._sealed("Pin.json", audit.PIN))
        audit._sealed("fiction.py", pins["fiction.py"])
        row = run_path(str(audit._BASE/"fiction.py"))["row"]
        rows = [row(0, 1), row(1, 2), row(2, 3, 3, 4), row(3, 4),
                row(4, 5, principal=750000), row(5, 6, status="impact")]
        cls.example = cls.feed["build"](rows)

    def setUp(self):
        self.model = deepcopy(self.example)

    def reject(self, model):
        with self.assertRaises(ValueError):
            audit.validate(model)

    def test_read_only_exact_model(self):
        self.assertIsNone(audit.validate(self.model))
        self.assertEqual(self.model, self.example)
        self.assertIsNone(audit.validate(json.loads(json.dumps(self.model, sort_keys=True))))

    def test_every_row_field_required_even_inside_join(self):
        self.assertEqual(self.model["groups"][0]["indices"], [0, 1])
        self.assertEqual(self.model["rows"][1].keys(), self.feed["FIELDS"])
        for name in sorted(self.feed["FIELDS"]):
            with self.subTest(name=name):
                changed = deepcopy(self.model)
                del changed["rows"][1][name]
                self.reject(changed)

    def test_all_presentation_fields_required(self):
        for path in ((), ("totals",), ("groups", 0), ("tracks", 0), ("tracks", 0, "groups", 0)):
            part = self.model
            for key in path:
                part = part[key]
            for field in part:
                changed = deepcopy(self.model)
                target = changed
                for key in path:
                    target = target[key]
                del target[field]
                with self.subTest(path=path, field=field):
                    self.reject(changed)

    def test_wrong_prior_link_in_each_view(self):
        for groups in (self.model["groups"], self.model["tracks"][0]["groups"]):
            group = next(g for g in groups if g["prior"] is not None)
            previous = group["prior"]
            group["prior"] = 2
            self.reject(self.model)
            group["prior"] = previous

    def test_wrong_group_membership_preserving_totals(self):
        for groups in (self.model["groups"], self.model["tracks"][0]["groups"]):
            a, b = groups[:2]
            a["indices"][-1], b["indices"][0] = b["indices"][0], a["indices"][-1]
            self.reject(self.model)
            a["indices"][-1], b["indices"][0] = b["indices"][0], a["indices"][-1]

    def test_track_key_order_and_state(self):
        for name in ("asset", "pool", "principal"):
            changed = deepcopy(self.model)
            changed["tracks"][0][name] += 1
            self.reject(changed)
        self.model["tracks"].reverse()
        self.reject(self.model)
        self.model["tracks"].reverse()
        self.model["groups"][0]["state"] = "approved"
        self.reject(self.model)

    def test_duplicate_gap_and_reorder(self):
        for method in ("duplicate", "gap", "reorder"):
            changed = deepcopy(self.model)
            rows = changed["rows"]
            if method == "duplicate":
                rows.append(deepcopy(rows[-1]))
            elif method == "gap":
                del rows[1]
            else:
                rows[0], rows[1] = rows[1], rows[0]
            self.reject(changed)

    def test_bool_and_float_are_not_integer_metadata(self):
        for path, wrong in ((("version",), True), (("groups", 0, "first"), False),
                            (("totals", "rows"), 6.0), (("tracks", 0, "asset"), True)):
            changed = deepcopy(self.model)
            obj = changed
            for key in path[:-1]:
                obj = obj[key]
            self.assertEqual(obj[path[-1]], wrong)
            obj[path[-1]] = wrong
            self.reject(changed)

    def test_surplus_fields_and_wrong_shapes(self):
        for model in (None, {}, [], {"rows":[]}, dict(self.model, unsolicited=True),
                      dict(self.model, groups=tuple(self.model["groups"]))):
            self.reject(model)
        self.model["rows"][0]["unknown"] = False
        self.reject(self.model)

    def test_truncation_requires_external_fingerprint(self):
        self.model["rows"].pop()
        self.reject(self.model)
        shorter = self.feed["build"](self.model["rows"])
        self.assertIsNone(audit.validate(shorter))

    def test_pin_change_prevents_loading(self):
        audit._load.cache_clear()
        with patch.object(Path, "read_bytes", return_value=b"changed"), patch.object(audit, "run_path") as load:
            self.reject(self.model)
            load.assert_not_called()


if __name__ == "__main__":
    unittest.main()
