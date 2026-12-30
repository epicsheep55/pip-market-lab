"""Fictional rows only. No display projection or saved outcomes are read."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest


here = Path(__file__).resolve().parent
audit = run_path(str(here / "audit.py"))
validate = audit["validate"]
fiction = run_path(str(here.parents[1] / "round49" / "fiction.py"))
row = fiction["row"]
build = fiction["feed"]["build"]


def fixture():
    source = build([row(0, 1), row(1, 2), row(2, 3, migration_at=1006.125)])
    first = dict(i=0, prior=None, market_prior=None, size_switch=False, prior_change=None,
                 prior_material=None, at=1000.125, migration_at=998.125, age="fresh",
                 age_s="2", elapsed_s=None, cycle_gap=None, gap=False, advanced=False,
                 state="veto", changed=[], kind="first", unknown=False, usable=False,
                 approved=False, topics=[])
    second = dict(first, i=1, prior=0, market_prior=0, at=1004.125, age_s="6",
                  elapsed_s="4", cycle_gap=0, kind="unchanged")
    third = dict(second, i=2, prior=1, market_prior=1, at=1008.125, migration_at=1006.125,
                 age_s="2", advanced=True, changed=["migration_at"], state="changed", kind="refresh")
    jumps = dict(all=[0, 1, 2], first=[0], repeat=[1, 2], refresh=[2], material=[],
                 unverified=[], unchanged=[1], unknown=[], gap=[], usable=[], approved=[],
                 size_switch=[], freshness=[], approval=[], sizing=[], route=[], safety=[], other=[])
    digest = sha256(json.dumps(source, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return source, dict(version=1, source_sha256=digest, items=[first, second, third],
                        jumps=jumps, counts={k: len(ids) for k, ids in jumps.items()})


def exercise(rows):
    source = build(rows)
    index = audit["_reconstruct"](source)
    validate(source, index)
    return index["items"], index["jumps"]


class Reconciliation(unittest.TestCase):
    def test_handwritten_index_and_no_mutation(self):
        source, index = fixture()
        self.assertIsNone(validate(source, index))
        self.assertEqual((source, index), fixture())

    def test_both_view_partitions_and_unfolded_pointers(self):
        rows = [row(0, 1), row(1, 1, 3, 4), row(2, 2), row(3, 2, 3, 4)]
        source = build(rows)
        self.assertEqual(len(source["groups"]), 4)
        self.assertEqual(source["tracks"][0]["groups"][0]["indices"], [0, 2])
        items, jumps = exercise(rows)
        self.assertEqual([x["prior"] for x in items], [None, None, 0, 1])
        self.assertEqual(jumps["unchanged"], [2, 3])
        for view in (source, source["tracks"][0]):
            with self.subTest(view=view["groups"][0]["indices"]):
                before = audit["_reconstruct"](source)
                view["groups"][0]["prior"] = 0
                with self.assertRaises(ValueError):
                    validate(source, before)
                view["groups"][0]["prior"] = None

    def test_switch_resumes_prior_amount_and_distinguishes_links(self):
        items, jumps = exercise([
            row(0, 1), row(1, 2, migration_at=1002), row(2, 3, principal=750000),
            row(3, 4, migration_at=1002), row(4, 5, migration_at=1006),
            row(5, 6, migration_at=1007, fee=29000), row(6, 7, migration_at=1007, fee=29000)])
        self.assertEqual(jumps["first"], [0, 2])
        self.assertEqual(jumps["size_switch"], [2, 3])
        self.assertEqual(jumps["sizing"], [2, 3, 5])
        self.assertEqual(jumps["refresh"], [1, 4])
        self.assertEqual(jumps["material"], [3, 5])
        self.assertEqual(jumps["gap"], [3])
        self.assertEqual([x["market_prior"] for x in items], [None, 0, 1, 2, 3, 4, 5])
        self.assertEqual([x["prior"] for x in items], [None, 0, None, 1, 3, 4, 5])
        self.assertEqual([x["prior_change"] for x in items], [None, None, None, 1, 1, 4, 5])
        self.assertEqual([x["prior_material"] for x in items], [None]*4 + [3, 3, 5])
        self.assertEqual(items[3]["changed"], [])
        self.assertEqual(items[3]["elapsed_s"], "8")

    def test_freshness_boundaries_and_evidence_rollback(self):
        rows = [row(0, 1, at=990, migration_at=900),
                row(1, 2, at=990.001, migration_at=900),
                row(2, 3, at=991, migration_at=991.05),
                row(3, 4, at=992, migration_at=None),
                row(4, 5, at=993, migration_at=989),
                row(5, 6, at=994, migration_at=988),
                row(6, 7, at=995, migration_at=988.0)]
        items, jumps = exercise(rows)
        self.assertEqual([x["age_s"] for x in items], ["90", "90.001", "-0.05", None, "4", "6", "7"])
        self.assertEqual(jumps["unknown"], [1, 2, 3])
        self.assertEqual(jumps["unverified"], [1, 2, 3])
        self.assertEqual(jumps["material"], [4, 5, 6])
        self.assertEqual(jumps["freshness"], [1, 2, 3, 4, 5, 6])
        self.assertEqual(items[1]["elapsed_s"], "0.001")
        self.assertFalse(items[6]["advanced"])

    def test_forward_clock_with_independent_gap(self):
        items, jumps = exercise([row(0, 1, at=20, migration_at=20),
                                 row(1, 2, at=140, migration_at=140),
                                 row(2, 3, at=260.0001, migration_at=260),
                                 row(3, 6, at=270.0001, migration_at=270)])
        self.assertEqual(jumps["refresh"], [1, 2, 3])
        self.assertEqual(jumps["gap"], [2, 3])
        self.assertEqual([x["cycle_gap"] for x in items], [None, 0, 0, 2])
        self.assertEqual([x["elapsed_s"] for x in items], [None, "120", "120.0001", "10"])
        self.assertEqual(items[1]["age_s"], "0")

    def test_unknown_initial_and_current_override(self):
        items, jumps = exercise([row(0, 1, status="missing"),
                                 row(1, 2, status="missing", migration_at=1001),
                                 dict(row(2, 3), covered=False), row(3, 4)])
        self.assertEqual(jumps["first"], [0])
        self.assertEqual(jumps["unverified"], [1, 2])
        self.assertEqual(jumps["unknown"], [0, 1, 2])
        self.assertEqual(jumps["material"], [3])
        self.assertEqual(items[2]["topics"], ["freshness", "route", "safety"])
        self.assertEqual(items[3]["prior_change"], 2)
        self.assertIsNone(items[3]["prior_material"])

    def test_quotes_and_approvals_protected_even_when_clock_advances(self):
        rows = [row(0, 1, status="impact")]
        for i in range(1, 5):
            rows.append(row(i, i+1, migration_at=999+i, status="usable" if i < 3 else "approved",
                            back=481111 if i < 3 else 542222))
        items, jumps = exercise(rows)
        self.assertEqual(jumps["refresh"], [])
        self.assertEqual(jumps["usable"], [1, 2, 3, 4])
        self.assertEqual(jumps["approved"], [3, 4])
        self.assertEqual(jumps["material"], [1, 2, 3, 4])
        # first-test-failure.txt expected an approval change at 1, but both
        # impact and usable examples retain exactly the same votes and veto.
        self.assertEqual(items[1]["topics"], ["sizing", "route", "safety"])
        self.assertEqual(jumps["approval"], [3])
        self.assertEqual(items[3]["topics"], ["approval", "sizing", "route"])
        self.assertEqual(items[2]["topics"], [])
        self.assertEqual(items[4]["topics"], [])

    def test_switch_forbids_neutral_refresh_on_reentry(self):
        items, jumps = exercise([row(0, 1), row(1, 2, principal=700000), row(2, 3, migration_at=999)])
        self.assertEqual(jumps["material"], [2])
        self.assertEqual(items[2]["topics"], ["sizing"])
        self.assertEqual(items[2]["changed"], ["migration_at"])

    def test_bad_digest_counts_or_optional_looking_fields(self):
        source, expected = fixture()
        for key in expected["items"][0]:
            index = deepcopy(expected)
            del index["items"][0][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(source, index)
        for section, key, bad in (("counts", "first", True), ("counts", "unknown", 1),
                                  ("jumps", "unchanged", [True]), ("jumps", "all", [0, 2, 1]),
                                  ("jumps", "repeat", [1, 1]), ("jumps", "usable", [0])):
            index = deepcopy(expected)
            index[section][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(source, index)
        for index in (dict(expected, version=True), dict(expected, source_sha256="0"*64),
                      dict(expected, items=expected["items"][:-1]), dict(expected, added=False)):
            with self.assertRaises(ValueError):
                validate(source, index)

    def test_tamper_item_and_source(self):
        source, expected = fixture()
        for key, bad in dict(i=2.0, prior=0, market_prior=True, prior_change=1,
                             prior_material=0, approved=True, unknown=0, elapsed_s="4.0",
                             changed=[], state="approved", topics=["other"], gap=True).items():
            index = deepcopy(expected)
            index["items"][2][key] = bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(source, index)
        for key in ("i", "migration_at", "back", "veto", "confirmed"):
            malformed = deepcopy(source)
            del malformed["rows"][1][key]
            with self.subTest(key=key), self.assertRaises(ValueError):
                validate(malformed, expected)


if __name__ == "__main__":
    unittest.main()
