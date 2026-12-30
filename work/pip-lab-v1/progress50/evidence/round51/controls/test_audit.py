"""Read only the published edition and its allowed static summaries."""
from copy import deepcopy
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path
import unittest
from unittest.mock import patch


spec = spec_from_file_location("round51_controls", Path(__file__).with_name("audit.py"))
audit = module_from_spec(spec)
spec.loader.exec_module(audit)


class HistoricalTotals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path(__file__).resolve().parents[6]
        proof = json.loads((root/audit._BASE/"steps/Proof-38504e8bc032.json").read_bytes())
        raw = (root/"outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if not (sha256(raw).hexdigest() == proof["page"] ==
                "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109"):
            raise ValueError("Unexpected page edition")
        if not all(proof["source"][n] == v for n, v in audit.SOURCES.items()):
            raise ValueError("Unapproved summary")
        cls.html = raw.decode("utf-8")
        cls.original = json.JSONDecoder().raw_decode(cls.html.split("const model=", 1)[1])[0]

    def setUp(self):
        self.model = deepcopy(self.original)

    def test_combined(self):
        result = audit.proof(self.model, self.html)
        self.assertEqual(result["issues"], [])
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual(result["counts"]["full"], dict(cash=30, extra=15, no_best=27,
                         no_asset=2, no_month=26, control=0, passive=36, sales=32))
        self.assertEqual(result["counts"]["restart"], dict(cash=5, extra=2, no_best=0,
                         no_asset=1, no_month=0, control=29, passive=7, sales=0))
        self.assertEqual(result["denominators"]["control"], 36)
        self.assertEqual(result["denominators"]["extra"], 20)
        self.assertEqual(result["denominators"]["sales"], 40)

    def test_each_total(self):
        for span in ("full", "restart"):
            for metric in audit.DENOMINATORS:
                m = deepcopy(self.original)
                m["history"]["0"][span]["counts"][metric] += 1
                with self.subTest(span=span, metric=metric), self.assertRaises(ValueError):
                    audit.proof(m, self.html)

    def test_matching_tampered_increment_and_total(self):
        for name in ("0", "47"):
            self.model["history"][name]["restart"]["counts"]["no_best"] = 1
        with self.assertRaises(ValueError):
            audit.proof(self.model, self.html)

    def test_no_daily_self_comparison(self):
        self.model["history"]["daily"]["full"]["counts"]["control"] = 0
        with self.assertRaises(ValueError):
            audit.proof(self.model, self.html)

    def test_swapped_start(self):
        entry = self.model["history"]["47"]
        entry["full"], entry["restart"] = entry["restart"], entry["full"]
        with self.assertRaises(ValueError):
            audit.proof(self.model, self.html)

    def test_incorrect_daily_denominator(self):
        self.model["history"]["0"]["restart"]["daily_cases"] = 40
        with self.assertRaises(ValueError):
            audit.proof(self.model, self.html)

    def test_wrong_denominator_in_display(self):
        for old, new in (("t.cases/2", "t.cases"), ("?t.daily_cases:", "?t.cases:"),
                         ("if(!(key in t.counts))continue;", "")):
            with self.subTest(change=old), self.assertRaises(ValueError):
                audit.proof(self.model, self.html.replace(old, new))

    def test_historical_credit_withheld(self):
        self.model["steps"][3]["gone"] = 4
        with self.assertRaises(ValueError):
            audit.proof(self.model, self.html)

    def test_unsealed_summary_fails(self):
        with patch.object(Path, "read_bytes", return_value=b"changed"), self.assertRaises(ValueError):
            audit.proof(self.model, self.html)


if __name__ == "__main__":
    unittest.main()
