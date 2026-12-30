"""Python 3.12 -B -I -S test_audit.py. No page execution or browser."""
from copy import deepcopy
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("size_audit45", Path(__file__).with_name("audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


class SizeAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = (audit.ROOT / "outputs/Pip-Strategies/Roadmap.html").read_bytes()
        if sha256(raw).hexdigest() != "1f6c84e55ab7896d29e9f9912a7d6a073d17a82b578f62cd351ef59340ff5124":
            raise ValueError("Review new page before checking")
        cls.html = raw.decode("utf-8")
        cls.model = json.JSONDecoder().raw_decode(cls.html.split("const model=", 1)[1])[0]
        cls.source = audit._index(audit._source("steps/size/Conditional.json")["rows"])

    def test_model_and_static_display(self):
        before = deepcopy(self.model["sizes"])
        result = audit.proof(self.model, self.html)
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertEqual((result["cases"],result["displayed_fields"],result["possible"],result["blocked"]),
                         (24,240,16,8))
        self.assertEqual(self.model["sizes"], before)

    def test_exact_tiers_and_limits(self):
        for key,row in self.source.items():
            capital, tier, _, bridge = key
            audit._reconstruct(key, row)
            self.assertEqual(row["possible"], bridge == 0 or tier == 1000)
            self.assertEqual(row["required"] is None, not row["possible"])
            literal = capital*tier
            self.assertEqual(literal == row["plan_cents"]*10000, capital == 800)
            if row["possible"]:
                self.assertLess(row["required"],row["recover"])

    def test_published_example(self):
        r = self.source[800,1000,170,1]
        self.assertEqual((r["principal"],r["need95"],r["required"],r["recover"]),
                         (706546,677338,683148,803179))
        self.assertEqual(format(float(r["deposit"])*100, ".2f"), "9.05")
        self.assertEqual(format(r["principal"]/1000000, ".6f"), "0.706546")

    def test_single_micro_usdc_error(self):
        for field in ("principal","recover","required"):
            model = {"sizes": deepcopy(self.model["sizes"])}
            model["sizes"][0][field] += 1
            self.assertRaisesRegex(ValueError, field, audit.proof, model, self.html)

    def test_false_is_not_zero_or_an_amount(self):
        for field, value in (("bridge", False), ("possible", 1), ("deposit", 0.044858)):
            model = {"sizes": deepcopy(self.model["sizes"])}
            model["sizes"][0][field] = value
            self.assertRaises(ValueError, audit.proof, model, self.html)

    def test_missing_or_duplicate_combinations(self):
        rows = self.model["sizes"]
        for subset in (rows[:-1],rows[:-1]+rows[:1]):
            self.assertRaises(ValueError, audit._index, subset)

    def test_wrong_display_precision_or_rate(self):
        for source,replacement in (("toFixed(6)","toFixed(5)"), ("r.deposit)*100", "r.deposit)*10"),
                ("usdc(r.recover)","usdc(r.required)"), ("7.5%</option>", "75%</option>"),
                ("50,000 lamports each way","50,000 lamports combined")):
            self.assertRaises(ValueError, audit._view, self.html.replace(source,replacement))

    def test_currency_boundary_and_deposit_validation(self):
        key = (800,1000,170,1)
        row = self.source[key]
        for field, value in (("rent_lamports",767350),("margin","0"),("deposit","0"),
                             ("charge","0"),("required",row["required"]-1),("recover",row["recover"]-1)):
            self.assertRaises(ValueError,audit._reconstruct,key,dict(row,**{field:value}))

    def test_source_change_stops_check(self):
        with patch.object(Path, "read_bytes", return_value=b""):
            self.assertRaisesRegex(ValueError, "Review changed source", audit.proof, self.model, self.html)


if __name__ == "__main__":
    unittest.main()
