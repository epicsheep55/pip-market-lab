"""PIP-412. Synthetic exercises only, including explicit omissions and full rebuilds."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import unittest

HERE = Path(__file__).resolve().parent
OLD = HERE.parent/"round49"
overlay = run_path(str(HERE/"overlay.py"))
canonical, build, validate = (overlay[k] for k in ("canonical","build","verify"))
factory = run_path(str(OLD/"fiction.py"))
feed = factory["feed"]["build"]
sample = factory["row"]


def timeline():
    return feed([
        sample(0,1,at=1100,migration_at=1090),
        sample(1,1,3,4,at=1100.25,migration_at=1090),
        sample(2,2,at=1133.125,migration_at=1123.125),
        sample(3,2,3,4,at=1133.25,migration_at=1111,status="impact"),
        sample(4,3,at=1140,migration_at=1130,status="impact"),
        sample(5,4,at=1150,migration_at=1140,status="impact"),
        sample(6,5,at=1160,migration_at=1140,status="impact"),
        sample(7,6,at=1170,migration_at=1160,principal=750000),
        sample(8,8,at=1180,migration_at=1170,status="impact"),
        sample(9,9,at=1190,migration_at=None),
        sample(10,10,at=1200,migration_at=None),
        sample(11,11,at=1210,migration_at=1190),
        sample(12,12,at=1220,migration_at=1170),
        sample(13,13,at=1260,migration_at=1170),
        sample(14,14,at=1260.000001,migration_at=1170),
    ])


class Overlay(unittest.TestCase):
    def test_neutral_is_a_link_not_a_deletion(self):
        model = timeline()
        before = canonical(model)
        app = build(model)
        self.assertEqual(canonical(model), before)
        self.assertEqual(app["source_sha256"],sha256(before).hexdigest())
        self.assertEqual(app["jumps"]["all"], list(range(15)))
        self.assertEqual(app["jumps"]["refresh"], [2,5])
        self.assertEqual(app["items"][2]["state"],"changed")
        self.assertEqual(app["items"][2]["changed"],["migration_at"])
        self.assertEqual(app["items"][2]["elapsed_s"],"33.125")
        self.assertEqual(app["items"][2]["age_s"],"10")
        self.assertEqual(app["items"][2]["topics"],[])
        self.assertEqual(app["items"][4]["topics"],["approval","route","safety"])
        self.assertEqual(app["items"][5]["prior_material"],4)
        self.assertEqual(app["items"][6]["prior_change"],5)
        self.assertEqual(app["items"][6]["prior_material"],4)
        self.assertTrue(validate(model,app))

    def test_prior_and_switch_keep_distinct_quantities(self):
        index = build(timeline())
        a,b = index["items"][7:9]
        self.assertEqual((a["prior"],a["market_prior"],a["kind"]),(None,6,"first"))
        self.assertEqual((b["prior"],b["market_prior"],b["kind"]),(6,7,"material"))
        self.assertEqual(b["cycle_gap"],2)
        self.assertTrue(b["gap"])
        self.assertEqual(index["jumps"]["size_switch"],[7,8])
        self.assertEqual(a["topics"],["sizing"])
        self.assertEqual(b["topics"],["sizing"])

    def test_reversal_and_unverified_age(self):
        index=build(timeline())
        self.assertEqual(index["jumps"]["unverified"],[9,10,14])
        self.assertIsNone(index["items"][10]["age_s"])
        self.assertIn("freshness",index["items"][12]["topics"])
        self.assertFalse(index["items"][12]["advanced"])
        self.assertEqual(index["items"][12]["kind"],"material")
        self.assertEqual(index["items"][13]["age_s"],"90")
        self.assertEqual(index["items"][14]["age"],"stale")
        self.assertEqual(index["items"][14]["age_s"],"90.000001")
        self.assertIn(14,index["jumps"]["unknown"])

    def test_clock_changes_do_not_hide_quotes_or_approval(self):
        for status in ("usable","approved"):
            model=feed([sample(i,i+1,migration_at=999+i,status=status,back=540000) for i in range(3)])
            idx=build(model)
            self.assertEqual(idx["jumps"]["material"],[1,2])
            self.assertEqual(idx["jumps"]["usable"],[0,1,2])
            self.assertEqual(idx["jumps"]["refresh"],[])
            self.assertEqual(idx["jumps"]["approved"],[0,1,2] if status=="approved" else [])
            self.assertTrue(validate(model,idx))

    def test_exact_gap_remains_exposed_on_a_refresh(self):
        model=feed([sample(0,1,at=1000,migration_at=995),
                    sample(1,4,at=1120.000001,migration_at=1110)])
        idx=build(model)
        self.assertEqual(idx["jumps"]["refresh"],[1])
        self.assertEqual(idx["jumps"]["gap"],[1])
        self.assertEqual(idx["items"][1]["elapsed_s"],"120.000001")
        self.assertEqual(idx["items"][1]["cycle_gap"],2)
        self.assertTrue(validate(model,idx))

    def test_unverified_first_item_remains_unknown(self):
        model=feed([sample(0,1,migration_at=1050),sample(1,2,migration_at=None)])
        idx=build(model)
        self.assertEqual(idx["jumps"]["first"],[0])
        self.assertEqual(idx["jumps"]["unknown"],[0,1])
        self.assertEqual(idx["jumps"]["unverified"],[1])
        self.assertEqual(idx["items"][0]["age_s"],"-49.875")
        self.assertTrue(validate(model,idx))

    def test_frozen_example_source_groups_never_rewritten(self):
        model = factory["example"]()["model"]
        prior = deepcopy(model)
        index = build(model)
        self.assertEqual(model,prior)
        self.assertEqual(len(index["items"]),30)
        self.assertEqual(index["jumps"]["usable"],[12,13,14,15,16])
        self.assertEqual(index["jumps"]["approved"],[15,16])
        self.assertEqual(index["items"][11]["prior"],10)
        self.assertEqual(index["items"][11]["changed"],[])
        self.assertTrue(validate(model,index))

    def test_omitted_or_renumbered_input_cannot_keep_original_fingerprint(self):
        model=timeline()
        index=build(model)
        shorter=feed(model["rows"][:-1])
        self.assertNotEqual(index["source_sha256"],build(shorter)["source_sha256"])
        with self.assertRaises(ValueError):
            validate(shorter,index)
        for path in [(k,) for k in model]+[("groups",0,"indices"),("tracks",0,"groups"),
                                           ("rows",2,"at"),("rows",2,"migration_at")]:
            bad=deepcopy(model)
            x=bad
            for k in path[:-1]:
                x=x[k]
            del x[path[-1]]
            with self.subTest(path=path),self.assertRaises(ValueError):
                build(bad)

    def test_index_cannot_override_the_feed(self):
        model=timeline()
        index=build(model)
        for path,value in [(("counts","material"),99),(("jumps","all"),[]),
                           (("items",2,"prior"),1),(("items",4,"prior_change"),None),
                           (("items",4,"changed"),[]),(("items",8,"kind"),"refresh"),
                           (("items",12,"at"),0),(("items",14,"unknown"),False),
                           (("version",),True),(("live_authority",),True)]:
            bad=deepcopy(index)
            x=bad
            for k in path[:-1]:
                x=x[k]
            x[path[-1]]=value
            with self.subTest(path=path),self.assertRaises(ValueError):
                validate(model,bad)

    def test_index_is_memory_independent(self):
        model=timeline()
        raw=canonical(model)
        index=build(model)
        index["items"][2]["changed"].clear()
        index["jumps"]["all"].clear()
        self.assertEqual(canonical(model),raw)
        self.assertEqual(build(json.loads(raw))["items"][2]["changed"],["migration_at"])


if __name__=="__main__":
    unittest.main()
