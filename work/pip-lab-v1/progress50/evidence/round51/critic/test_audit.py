"""Tampering with the in-memory roadmap only. No browser or market evidence."""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import unittest

api = run_path(str(Path(__file__).with_name("audit.py")))
proof = api["proof"]


class TenRuleWarningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        page = (api["ROOT"]/"outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if sha256(page).hexdigest() != api["PAGE"]:
            raise ValueError("Page changed")
        cls.html = page.decode("utf-8-sig")
        cls.model = json.JSONDecoder().raw_decode(cls.html.split("const model=",1)[1])[0]

    def test_sources_and_counts(self):
        path = api["ROOT"]/api["PREFIX"]/"steps/Proof-38504e8bc032.json"
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
        self.assertEqual(manifest["page"],api["PAGE"])
        for name, sha in api["SOURCES"].items():
            self.assertEqual(manifest["source"][name],sha)
        checked = proof(self.model,self.html)
        self.assertEqual(checked["result"],dict(replayed_records=96,fresh_trades=0,
                         matched_last_block_results=28,old_continuing_blocks=144,opposite_cash_directions=37,
                         positive_all_four=0,free_after_coin_full=10,free_after_coin_restart=4))
        self.assertEqual(len(checked["issues"]),4)

    def test_no_winner_or_fresh_credit(self):
        for path,value in ((("steps",1,"gone"),1),(("steps",3,"gone"),96),
                           (("funnel","paper","done"),96),
                           (("steps",1,"observation"),"Select the best performer."),
                           (("steps",3,"observation"),"96 new sales.")):
            model = deepcopy(self.model)
            target = model
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            with self.subTest(path=path), self.assertRaises(ValueError):
                proof(model,self.html)

    def test_reject_unqualified_guide(self):
        for text in ("The two price feeds cover the same dates.",
                     "The short period repeats dates from the long one.",
                     "These percentages describe past cases and cannot predict profits.",
                     "Started again with $8 on August 1.", "The account carries over between periods.",
                     "Both used the same feed.", "The extra charge is $0.0002 each way.",
                     "All 96 sales already appear in the long history.",
                     "This page cannot authorize or place a trade."):
            with self.subTest(text=text), self.assertRaises(ValueError):
                proof(self.model,self.html.replace(text,""))

    def test_no_pooling_or_period_relabeling(self):
        for period in ("full","restart"):
            for name in ("cash","extra","sales","control"):
                model=deepcopy(self.model)
                model["history"]["0"][period]["counts"][name] += 1
                with self.subTest(period=period, name=name), self.assertRaises(ValueError):
                    proof(model,self.html)
            for rule in ("0","daily","47"):
                model=deepcopy(self.model)
                model["periods"][rule][period]["bars"][0]["gain"] += 1
                with self.subTest(period=period, rule=rule), self.assertRaises(ValueError):
                    proof(model,self.html)
                model=deepcopy(self.model)
                model["cross"][rule][period]["free"] += 1
                with self.subTest(period=period, waiver=rule), self.assertRaises(ValueError):
                    proof(model,self.html)
        changed=deepcopy(self.model)
        changed["periods"]["47"]["full"]["always"]=4
        with self.assertRaises(ValueError):
            proof(changed,self.html)


if __name__ == "__main__":
    unittest.main()
