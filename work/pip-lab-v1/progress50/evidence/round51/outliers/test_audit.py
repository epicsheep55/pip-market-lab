"""Only the approved page and matching sealed summary documents."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import unittest

audit = run_path(str(Path(__file__).with_name("audit.py")))


class PublishedSamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (audit["ROOT"]/"outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if sha256(raw).hexdigest()!=audit["PAGE"]:
            raise ValueError("Page version changed")
        cls.page = raw.decode()
        cls.model,_ = json.JSONDecoder().raw_decode(cls.page.split("const model=",1)[1])
        cls.output = audit["proof"](cls.model,cls.page)

    def test_distinct_windows(self):
        counts = self.output["result"]
        self.assertEqual(counts["earlier"],[179,144,37,1,0])
        self.assertEqual(counts["latest"],[90,76,6,0])
        self.assertEqual((counts["all_vetoes"],counts["both_risk_approvals"]),(90,0))

    def test_hidden_changes_and_overlap(self):
        c = self.output["result"]
        self.assertEqual((c["hidden"],c["retained"]),(32,58))
        self.assertEqual((c["changes_hidden"],c["preliminary_hidden"],c["first_preliminary_hidden"]),(3,2,1))
        self.assertEqual(c["elapsed_seconds"],"37.8082614")
        self.assertEqual((c["hidden_seconds"],c["also_retained_seconds"]),(24,24))
        self.assertFalse(c["delay_applied"])
        self.assertIsNone(c["time_saved"])
        self.assertIsNone(c["price_improvement"])

    def test_published_wording(self):
        notes = self.output["issues"]
        self.assertEqual(len(notes),2)
        self.assertIn("both risk approvals",notes[0])
        self.assertIn("same market and amount",notes[1])

    def test_substituting_former_price_is_detected(self):
        edited = self.page.replace("<b>0</b>Usable pairs","<b>1</b>Usable pairs")
        self.assertEqual(len(audit["proof"](self.model,edited)["issues"]),3)

    def test_time_and_link_changes_detected(self):
        edited = self.page.replace("38 seconds","39 seconds")
        model = deepcopy(self.model)
        model["links"]["revisit"] = model["links"]["proof"]
        self.assertEqual(len(audit["proof"](model,edited)["issues"]),4)


if __name__ == "__main__":
    unittest.main()
