"""Tamper controls for the exact approved publication and progress boundaries."""
from copy import deepcopy
import json
from pathlib import Path
from runpy import run_path
import unittest


M=run_path(str(Path(__file__).with_name("delta.py")))
P=M["P"]
gate=M["gate"]


class Changes(unittest.TestCase):
    def setUp(self):
        self.rows,self.pins=M["inputs"]()
        self.model=M["rebuild"](self.rows)

    def replace(self,name,key,value):
        path=P+name
        doc=json.loads(self.rows[path])
        doc[key]=value
        self.rows[path]=json.dumps(doc).encode()

    def test_reconstruction(self):
        self.assertEqual(self.model,M["extract"](self.rows[M["PAGE"]]))
        draft=M["extract"](self.rows[M["DRAFT"]])
        self.assertEqual({k:v for k,v in self.model.items() if k!="links"},
                         {k:v for k,v in draft.items() if k!="links"})
        self.assertNotEqual(self.model["links"],draft["links"])
        self.assertFalse(set(M["EXTRA"]) & json.loads(self.rows[M["PROOF"]])["source"].keys())

    def test_transfer_without_credit(self):
        out=gate(self.model,self.rows)
        self.assertEqual(out["steps"],[[1,4],[0,1],[0,1],[0,100],[0,4],None])
        self.assertEqual(out["fresh_trades"],0)
        self.assertEqual(out["official_credit"],0)
        self.assertFalse(out["live_authority"])
        self.assertEqual(set(out["excluded_from_primary"]),{"PIP-395","PIP-400"})

    def test_added_rule_or_fee_variant(self):
        for extra in ("49","51","600"):
            doc=deepcopy(self.model)
            doc["order"].append(extra)
            with self.assertRaises(AssertionError):
                gate(doc,self.rows)

    def test_false_progress(self):
        for key in range(5):
            doc=deepcopy(self.model)
            doc["steps"][key]["gone"]+=1
            with self.assertRaises(AssertionError):
                gate(doc,self.rows)

    def test_no_unobserved_advance(self):
        orig=self.rows.copy()
        for name,flag in (("ideas/round49/Release.json","passed"),
                          ("costs/round51/Release.json","live_authority"),
                          ("steps/revisit/Agreement.json","price_credit"),
                          ("evidence/round35/Status.json","funded_trial_ready")):
            self.rows=orig.copy()
            self.replace(name,flag,True)
            with self.subTest(source=name),self.assertRaises(AssertionError):
                gate(self.model,self.rows)

    def test_tie_counterexample(self):
        path=P+"ops/Tenth.json"
        doc=json.loads(self.rows[path])
        doc["detail"]["0"]["full"]["items"][0]["drop_free"]="8.000000000000"
        self.rows[path]=json.dumps(doc).encode()
        with self.assertRaises(AssertionError):
            gate(self.model,self.rows)

    def test_detached_markup(self):
        old=self.rows.copy()
        for key in (M["DRAFT"],M["PAGE"],P+"steps/Outcomes.html"):
            self.rows=old.copy()
            self.rows[key]+=b" "
            with self.assertRaises(AssertionError):
                M["rebuild"](self.rows)


if __name__=="__main__":
    unittest.main()
