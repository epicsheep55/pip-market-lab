"""No runtime pages or study code. Python 3.12 -B -I -S test_audit.py."""
from decimal import Decimal as D
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("archived_fees57", Path(__file__).with_name("audit.py"))
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def archive(file, pin):
    raw = (Path(__file__).resolve().parents[1]/"archive"/file).read_bytes()
    if sha256(raw).hexdigest()!=pin:
        raise ValueError("Archive changed")
    return raw.decode("utf8")


class FeePanels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = archive("Roadmap.txt","648852dd22d3b25ebfc9d33c4d6da84d62b25322daaa54a60e539ff2eb3e9b7f")
        cls.scan = archive("ScanReview.txt","3fdf098623d9ddf641ecac7f0352efc0eb49a903f0442e688e7adabeaddcae28")

    def test_sealed_values(self):
        p = audit.proof(self.html,self.scan)
        self.assertEqual(p["issues"],[])
        self.assertEqual(p["rounded_component_gaps"],[["full","kucoin","0"],["restart","binance","200"]])

    def test_positive_means_strictly_above_eight(self):
        for cash,count in (("7.99999",None),("8",None),("8.00001",0),("8.03",0),("8.0300001",1),("8.06",1)):
            self.assertEqual(audit._boundary(D(cash),30000),count)

    def test_both_restart_boundaries(self):
        for cash,n in (("8.007062451639",11),("8.015784844606",26)):
            self.assertEqual(audit._boundary(D(cash),600),n)
            self.assertEqual(audit._boundary(D(cash),30000),0)

    def test_reject_rounded_table_tamper(self):
        for tag, field in (("peer","gross"),("reserved","cash"),("reserved","no_best"),("peer","cost")):
            prefix, tail = self.html.split("const model=",1)
            model,end = json.JSONDecoder().raw_decode(tail)
            model[tag]["full"]["0"]["kucoin"][field] = "8.00000"
            edited = prefix+"const model="+json.dumps(model)+tail[end:]
            self.assertTrue(audit.proof(edited,self.scan)["issues"])

    def test_zero_and_absent_boundary_are_distinct(self):
        prefix,tail = self.html.split("const model=",1)
        model,end = json.JSONDecoder().raw_decode(tail)
        model["failures"]["full"]["30000"]["kucoin"]["30000"] = 0
        edited = prefix+"const model="+json.dumps(model)+tail[end:]
        self.assertEqual(audit.proof(edited,self.scan)["issues"],["Failure counts differ"])

    def test_wrong_scale_or_charged_leg(self):
        for old,new in (("0.06¢ each way","0.6¢ each way"),("100*(Number(row.cash)-8)","Number(row.cash)-8"),
                        ("scenario.kucoin['30000']","scenario.kucoin['600']")):
            self.assertTrue(audit.proof(self.html.replace(old,new),self.scan)["issues"])

    def test_pin_failure(self):
        with patch.object(Path,"read_bytes",return_value=b"changed"):
            self.assertTrue(audit.proof(self.html,self.scan)["issues"])


if __name__=="__main__":
    unittest.main()
