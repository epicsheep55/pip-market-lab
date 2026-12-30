"""Integrated projection tests on saved reports. No scanner access."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
from unittest import TestCase,main
from unittest.mock import patch
import json

HERE=Path(__file__).resolve().parent
F=run_path(str(HERE/"progress.py"))


class Projection(TestCase):
    def setUp(self):
        self.data=F["report"]()

    def test_saved_report(self):
        self.assertTrue(F["verify"](json.loads((HERE/"Progress.json").read_bytes())))
        self.assertTrue(self.data["diagnostic_only"])
        self.assertIs(self.data["live_authority"],False)
        self.assertEqual(self.data["approved_markets"],0)

    def test_negative_authority(self):
        for key in ("paper","market"):
            altered=deepcopy(self.data)
            altered[key]["done"]+=1
            with self.assertRaises(ValueError):
                F["verify"](altered)
        self.assertRaises(TypeError,F["report"],self.data)

    def test_distinct_checks_and_denominators(self):
        self.assertEqual(self.data["market"],dict(done=1,total=4))
        self.assertEqual(self.data["paper"],dict(done=0,total=100))
        for j,item in enumerate(self.data["checks"]):
            self.assertEqual(self.data["stages"][j],item["id"])
            for key in ("all","exact50"):
                self.assertEqual(item[key],self.data[key][j])
            self.assertTrue(all(item[k].strip() for k in ("condition","blocker","next","example")))

    def test_count_losses_by_first_failed_stage(self):
        for key,expected in (("all",[35,107,36,1]),("exact50",[23,64,17,1])):
            values=self.data[key]
            actual=[a-b for a,b in zip(values,values[1:])]
            self.assertEqual(actual,expected)
            self.assertEqual(values[0],sum(actual)+values[-1])
            self.assertTrue(all(a>=b for a,b in zip(self.data["all"],self.data["exact50"])))

    def test_account_for_review_size(self):
        self.assertIn("size",self.data["repeat_scope"])
        variants=[n-r for n,r in zip(self.data["all"],self.data["repeats"]["all"])]
        self.assertEqual(variants,[55,27,14,1,0])
        self.assertEqual(self.data["pools"]["exact50"],
                         [n-r for n,r in zip(self.data["exact50"],self.data["repeats"]["exact50"])])

    def test_threshold_vs_profit(self):
        fee=self.data["fee_test"]
        self.assertTrue(fee["zero_fee_required"]<=fee["minimum"]<fee["principal"]<fee["required"])
        self.assertEqual(fee["minimum"]-fee["principal"],fee["zero_fee_gain"])
        self.assertEqual(fee["required"]-fee["zero_fee_required"],2*fee["fee_per_side"])

    def test_stale_snapshot_fails_before_read(self):
        original=F["report"].__globals__["SOURCES"]
        with patch.dict(original,{"steps/window/Rows.json":"0"*64}):
            with self.assertRaises(ValueError):
                F["report"]()
        self.assertTrue(F["verify"](self.data))


if __name__=="__main__":
    main()
