"""Read only the two archived strings and two pinned index documents."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest


HERE = Path(__file__).resolve().parent
module = run_path(str(HERE / "audit.py"))
inspect = module["_inspect"]


def archive(name):
    raw = (HERE.parent / "archive" / (name + ".txt")).read_bytes()
    if sha256(raw).hexdigest() != module["PAGES"][name]:
        raise ValueError("different page")
    return raw.decode("utf-8")


roadmap, scan = archive("Roadmap"), archive("ScanReview")
model = module["_packet"](scan)
index, summary = module["_sealed"]("Index"), module["_sealed"]("Summary")


class StatusTests(unittest.TestCase):
    def test_two_views_and_two_definitions(self):
        result = module["proof"](roadmap, scan)
        self.assertEqual(result, json.loads(json.dumps(result)))
        counts = result["counts"]
        self.assertEqual((counts["first"],counts["repeats"],counts["original_rows"]),(22,38,60))
        self.assertEqual((counts["timestamp_only"],counts["neutral_refreshes"]),(34,33))
        self.assertEqual(counts["original_jump_ids"],[8,22,58])
        self.assertEqual(counts["material_ids"],[8,10,22,58])
        self.assertEqual(counts["unverified_ids"],[55])
        self.assertEqual(counts["neutral_with_gap"],20)

    def test_swapping_archives_fails(self):
        with self.assertRaises(ValueError):
            module["proof"](scan, roadmap)

    def test_reappearing_visit_needs_two_predecessors(self):
        for key, replacement in (("prior",8), ("market_prior",3), ("size_switch",False),
                                 ("kind","refresh"), ("elapsed_s","0")):
            changed = deepcopy(index)
            changed["items"][10][key] = replacement
            with self.subTest(field=key), self.assertRaises(ValueError):
                inspect(model,changed,summary)

    def test_prior_jump_change(self):
        for key in ("prior_change","prior_material"):
            changed = deepcopy(index)
            changed["items"][22][key] = 10
            with self.assertRaises(ValueError):
                inspect(model,changed,summary)

    def test_never_rebrand_unknown_as_unchanged(self):
        changed = deepcopy(index)
        changed["items"][55]["kind"] = "unchanged"
        with self.assertRaises(ValueError):
            inspect(model,changed,summary)

    def test_missing_singleton_in_either_view(self):
        for key in ("global","selected"):
            changed = deepcopy(model)
            groups = changed["groups"] if key == "global" else changed["tracks"][0]["groups"]
            groups.pop()
            with self.subTest(view=key), self.assertRaises(ValueError):
                inspect(changed,index,summary)

    def test_lost_direct_jump_with_same_count(self):
        for key in ("material", "refresh", "gap", "size_switch", "unverified"):
            changed = deepcopy(index)
            changed["jumps"][key][0] = 0
            with self.subTest(key=key), self.assertRaises(ValueError):
                inspect(model,changed,summary)

    def test_rewritten_timestamp(self):
        changed = deepcopy(index)
        changed["items"][10]["migration_at"] = changed["items"][3]["migration_at"]
        with self.assertRaises(ValueError):
            inspect(model,changed,summary)

    def test_misleading_merged_count(self):
        changed = deepcopy(summary)
        changed["original"]["selected_total"]["joined"] = 1
        with self.assertRaises(ValueError):
            inspect(model,index,changed)


if __name__ == "__main__":
    unittest.main()
