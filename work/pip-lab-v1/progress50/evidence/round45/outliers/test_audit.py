"""Static tests of the pinned Roadmap with summary evidence only."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
from runpy import run_path
import unittest

audit = run_path(str(Path(__file__).with_name("audit.py")))
PAGE = "1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124"


class Sample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (audit["ROOT"]/"outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if hashlib.sha256(raw).hexdigest() != PAGE:
            raise ValueError("Approved page changed")
        cls.html = raw.decode("utf-8")
        cls.model,_ = json.JSONDecoder().raw_decode(cls.html.split("const model=",1)[1])
        cls.report = audit["proof"](cls.model,cls.html)

    def test_impact_and_denominators(self):
        for segment, impact, n, verified in (("all",34,37,17),("exact50",16,18,8)):
            r = self.report["result"][segment]
            self.assertEqual((r["impact"],r["rows"][2],r["verified_labels"],r["usable"]),
                             (impact,n,verified,1))

    def test_size_and_repeat_counts(self):
        a,b = (self.report["result"][k] for k in ("all","exact50"))
        self.assertEqual(a["market_sizes"],[55,27,14,1,0])
        self.assertEqual(b["market_sizes"],[30,14,8,1,0])
        self.assertEqual(a["repeats"],[124,117,23,0,0])
        self.assertEqual(b["repeats"],[75,68,10,0,0])

    def test_only_wording_findings_on_approved_page(self):
        self.assertEqual(len(self.report["issues"]),2)
        self.assertIn("buy checks",self.report["issues"][0])
        self.assertIn("other review",self.report["issues"][1])

    def test_new_number_mismatch(self):
        m = deepcopy(self.model)
        m["reasons"]["exact50"]["later"] += 1
        m["funnel"]["repeats"]["all"][0] += 1
        report = audit["proof"](m,self.html)
        self.assertEqual(len(report["issues"]),4)

    def test_approved_summaries_only(self):
        proof = audit["ROOT"]/audit["P"]/"steps/Proof-1f6c84e55ab7.json"
        pins = json.loads(proof.read_bytes())
        self.assertEqual(pins["page"],PAGE)
        for name, value in audit["SOURCES"].items():
            self.assertEqual(pins["source"][name],value)
            self.assertFalse(name.endswith("Rows.json"))


if __name__=="__main__":
    unittest.main()
