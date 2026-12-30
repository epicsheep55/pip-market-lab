"""PIP-412 adversarial checks, invented inputs only. No stored observations."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from json import dumps
from pathlib import Path
from runpy import run_path
import unittest


HERE = Path(__file__).resolve().parents[1]
FICTION = run_path(str(HERE.parent / "round49" / "fiction.py"))
row = FICTION["row"]
feed = FICTION["feed"]["build"]
build = run_path(str(HERE / "overlay.py"))["build"]

ITEM = set(("i prior market_prior size_switch prior_change prior_material at "
            "migration_at age age_s elapsed_s cycle_gap gap advanced state changed "
            "kind unknown usable approved topics").split())
TOPICS = set("freshness approval sizing route safety other".split())
KINDS = set("first refresh material unverified unchanged".split())
JUMPS = TOPICS | KINDS | set("all repeat unknown gap usable approved size_switch".split())


def digest(model):
    return sha256(dumps(model, ensure_ascii=False, sort_keys=True,
                        separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def objects(obj):
    if type(obj) is dict:
        yield obj
        for v in obj.values():
            yield from objects(v)
    if type(obj) is list:
        for v in obj:
            yield from objects(v)


class Adversary(unittest.TestCase):
    def checked(self, model):
        before = digest(model)
        index = build(model)
        self.assertEqual(before, digest(model))
        self.assertEqual(set(index), {"version", "source_sha256", "items", "jumps", "counts"})
        self.assertIs(type(index["version"]), int)
        self.assertEqual(index["version"], 1)
        self.assertEqual(index["source_sha256"], before)
        items, rows = index["items"], model["rows"]
        self.assertEqual([x["i"] for x in items], list(range(len(rows))))
        captions = {i: group for group in model["groups"] for i in group["indices"]}
        seen, market, changed, material = {}, {}, {}, {}
        expected = {name: [] for name in JUMPS}
        for i, (x, r) in enumerate(zip(items, rows, strict=True)):
            self.assertEqual(set(x), ITEM)
            self.assertIn(x["kind"], KINDS)
            self.assertEqual(x["state"], captions[i]["state"])
            self.assertEqual(x["changed"], captions[i]["changed"])
            self.assertTrue(set(x["topics"]) <= TOPICS)
            self.assertEqual(len(set(x["topics"])), len(x["topics"]))
            m = (r["asset"], r["pool"])
            key = (*m, r["principal"])
            p, any_size = seen.get(key), market.get(m)
            switch = any_size is not None and rows[any_size]["principal"] != r["principal"]
            self.assertIs(x["size_switch"], switch)
            self.assertEqual(x["market_prior"], any_size)
            self.assertEqual(x["prior"], p)
            self.assertEqual(x["prior_change"], changed.get(key))
            self.assertEqual(x["prior_material"], material.get(key))
            for field in ("at", "migration_at"):
                self.assertEqual(x[field], r[field])
            old = rows[p]["migration_at"] if p is not None else None
            now = r["migration_at"]
            self.assertIs(x["advanced"], old is not None and now is not None and now > old)
            dt = (Fraction(str(r["at"])) - Fraction(str(rows[p]["at"]))
                  if p is not None else None)
            missed = r["cycle"] - rows[p]["cycle"] - 1 if p is not None else None
            self.assertEqual(x["cycle_gap"], missed)
            self.assertEqual(Fraction(x["elapsed_s"]) if x["elapsed_s"] is not None else None, dt)
            if now is not None and r["at"] >= now:
                self.assertEqual(Fraction(x["age_s"]), Fraction(str(r["at"])) - Fraction(str(now)))
            self.assertIs(x["gap"], p is not None and (missed > 0 or dt > 120))
            self.assertEqual(p is None, x["kind"] == "first")
            if p is not None and x["unknown"]:
                self.assertEqual(x["kind"], "unverified")
            if switch:
                self.assertIn("sizing", x["topics"])
            if x["changed"]:
                changed[key] = i
            if x["kind"] == "material":
                material[key] = i
            seen[key], market[m] = i, i
            keys = {"all", x["kind"], *x["topics"]}
            if p is not None:
                keys.add("repeat")
            for name in ("unknown", "gap", "usable", "approved", "size_switch"):
                self.assertIs(type(x[name]), bool)
                if x[name]:
                    keys.add(name)
            for name in keys:
                expected[name].append(i)
        self.assertEqual(index["jumps"], expected)
        self.assertEqual(index["counts"], {k: len(v) for k, v in expected.items()})
        return items

    def test_every_omitted_field_and_weakened_model(self):
        # Include a joined veto and a singleton transition in both views.
        model = feed([row(0, 1), row(1, 2), row(2, 3, status="impact")])
        self.checked(model)
        for n, part in enumerate(objects(model)):
            for field in list(part):
                saved = part.pop(field)
                with self.subTest(section=n, omitted=field), self.assertRaises(ValueError):
                    build(model)
                part[field] = saved
        for part in objects(model):
            part["trusted"] = True
            with self.assertRaises(ValueError):
                build(model)
            del part["trusted"]
        for path, value in (
            (("version",), True), (("totals", "joined"), True),
            (("tracks", 0, "asset"), True), (("tracks", 0, "groups", 0, "first"), False),
            (("groups", 0, "count"), 2.0), (("groups", 0, "indices"), [0, True]),
            (("groups", 0, "indices"), [0, 0]), (("groups", 1, "changed"), []),
            (("tracks", 0, "groups", 1, "state"), "approved"),
            (("rows", 1, "at"), 999), (("rows", 1, "at"), model["rows"][0]["at"]),
            (("rows", 1, "i"), 0), (("rows", 1, "cycle"), 1),
            (("rows", 1, "veto"), 1), (("rows", 1, "fee"), 30000.0),
            (("rows", 1, "migration_at"), None), (("rows", 1, "at"), float("nan")),
            (("rows",), model["rows"][:-1]), (("rows",), model["rows"][::-1]),
            (("groups",), model["groups"][::-1]), (("tracks",), model["tracks"] * 2),
            (("tracks",), []), (("groups",), []),
        ):
            mutant = deepcopy(model)
            obj = mutant
            for field in path[:-1]:
                obj = obj[field]
            obj[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                build(mutant)

    def test_grouped_rows_and_nested_lists_are_not_hidden_or_shared(self):
        model = FICTION["example"]()["model"]
        items = self.checked(model)
        self.assertEqual(len(items), 30)
        self.assertGreater(model["totals"]["joined"], 0)
        before = digest(model)
        pristine = deepcopy(items)
        items[0]["changed"].append("macro")
        items[0]["topics"].append("approval")
        self.assertEqual(items[1:], pristine[1:])
        self.assertEqual(digest(model), before)
        self.assertEqual(build(model)["items"], pristine)

    def test_different_amounts_and_markets(self):
        rows = [
            row(0, 1), row(1, 2, migration_at=999),
            row(2, 3, asset=3, pool=4, principal=750000),
            row(3, 4, pool=5, principal=750000),
            row(4, 5, migration_at=1001),
            row(5, 6, principal=750000, status="usable", back=720000),
            row(6, 7, migration_at=1002), row(7, 8, migration_at=1002),
            row(8, 9, principal=750000, status="usable", back=720000),
            row(9, 10, migration_at=1002), row(10, 11, migration_at=1002),
        ]
        items = self.checked(feed(rows))
        self.assertEqual([x["kind"] for x in items],
                         "first refresh first first refresh first material unchanged material material unchanged".split())
        self.assertEqual([x["i"] for x in items if x["size_switch"]], [5, 6, 8, 9])
        self.assertEqual(items[6]["changed"], ["migration_at"])
        self.assertEqual(items[8]["changed"], [])
        self.assertEqual(items[10]["prior_change"], 6)
        self.assertEqual(items[10]["prior_material"], 9)

    def test_time_boundary_and_raw_changes(self):
        rows = [row(0, 1), row(1, 2, at=1088.125), row(2, 3, at=1088.126),
                row(3, 4, at=1090, migration_at=1089),
                row(4, 5, at=1091, migration_at=1088),
                row(5, 6, at=1092, migration_at=1089, fee=29000),
                row(6, 7, at=1093, migration_at=1090, fee=29000),
                row(7, 8, at=1213, migration_at=1212, fee=29000),
                row(8, 9, at=1333.125, migration_at=1333, fee=29000)]
        items = self.checked(feed(rows))
        self.assertEqual([x["kind"] for x in items],
                         "first unchanged unverified material material material refresh refresh refresh".split())
        self.assertEqual([x["age"] for x in items[:3]], ["fresh", "fresh", "stale"])
        self.assertEqual(Fraction(items[1]["age_s"]), 90)
        self.assertIn("freshness", items[4]["topics"])
        self.assertEqual(set(items[5]["changed"]), {"migration_at", "fee", "threshold"})
        self.assertEqual([x["i"] for x in items if x["gap"]], [8])

    def test_a_newer_timestamp_can_still_be_stale(self):
        rows = [row(0, 1, migration_at=905), row(1, 2, migration_at=906),
                row(2, 3, migration_at=1000), row(3, 4, migration_at=1001),
                row(4, 5, migration_at=1002, status="impact")]
        items = self.checked(feed(rows))
        self.assertEqual([x["kind"] for x in items],
                         "first unverified material refresh material".split())
        self.assertEqual(items[1]["changed"], ["migration_at"])
        self.assertTrue(items[1]["advanced"])
        self.assertEqual(items[1]["age"], "stale")
        self.assertTrue(items[1]["unknown"])
        self.assertIn("route", items[4]["topics"])
        self.assertIn("safety", items[4]["topics"])

    def test_unknown_and_recovery(self):
        rows = [row(0, 1, migration_at=None), row(1, 2, migration_at=None),
                row(2, 3, migration_at=1011), row(3, 4, migration_at=1011),
                row(4, 5, migration_at=1012, status="missing"),
                row(5, 6, migration_at=1013, status="missing"),
                row(6, 7, migration_at=1014), row(7, 8, migration_at=1015),
                row(8, 9, migration_at=1016)]
        rows[7]["confirmed"] = False
        items = self.checked(feed(rows))
        self.assertEqual([x["i"] for x in items if x["unknown"]], [0, 1, 2, 4, 5, 7])
        self.assertEqual([x["kind"] for x in items],
                         "first unverified unverified material unverified unverified material unverified material".split())
        self.assertEqual([x["age"] for x in items[:4]], ["unknown"] * 3 + ["fresh"])
        self.assertFalse(any(x["approved"] or x["usable"] for x in items))

    def test_approved_usable_and_stale_quote(self):
        rows = [row(i, i + 1, status=state, migration_at=m, back=back)
                for i, (state, m, back) in enumerate([
                    ("usable", 998, 481111), ("usable", 999, 481111),
                    ("approved", 1000, 542222), ("approved", 1001, 542222),
                    ("approved", 1001, 542222), ("approved", 900, 542222)])]
        items = self.checked(feed(rows))
        self.assertEqual([x["kind"] for x in items],
                         "first material material material unchanged unverified".split())
        self.assertEqual([x["i"] for x in items if x["approved"]], [2, 3, 4])
        self.assertTrue(all(x["usable"] for x in items))
        self.assertTrue(items[5]["unknown"])
        self.assertIn("approval", items[2]["topics"])


if __name__ == "__main__":
    unittest.main()
