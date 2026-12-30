"""Cross-check the eight retained controls only. No new scoring or prices."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path
import unittest

DLY=run_path(str(Path(__file__).with_name("daily.py")))


class Daily(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.counts,cls.cases=DLY["assess"]()
        cls.basis=DLY["breakdown"]()

    def test_count_subjects(self):
        self.assertEqual(len(self.cases),8)
        self.assertEqual(set(self.counts),{"full","restart"})
        for values in self.counts.values():
            self.assertNotIn("control",values)
            self.assertEqual(tuple(values),DLY["COLUMNS"])
            self.assertTrue(all(0<=value<=(2 if k=="extra" else 4) for k,value in values.items()))

    def test_cannot_hide_restart(self):
        full = [v for k,v in self.cases.items() if k.startswith("full|")]
        restart = [v for k,v in self.cases.items() if k.startswith("restart|")]
        self.assertEqual(sum(r["sales"] for r in full),809)
        self.assertEqual(sum(r["sales"] for r in restart),140)
        for r in restart:
            self.assertTrue(D(r["gross"])<0 and D(r["net"])<D(r["gross"]))
            self.assertEqual(r["sales"],35)
            self.assertEqual(D(r["best_coin"]),0)
            self.assertEqual(r["no_asset"],r["cash"])

    def test_full_qualifications(self):
        for key,r in self.cases.items():
            self.assertEqual(D(r["cash"])-D(r["best_sale"]),D(r["no_best"]))
            self.assertEqual(D(r["net"])-D(r["best_coin"]),D(r["net_without_best_coin"]))
            if key.startswith("full|"):
                self.assertEqual(r["top"],"ZEC")
                self.assertTrue(D(r["no_best"])>8>D(r["no_asset"]))

    def test_explain_every_margin_once(self):
        deltas=self.basis["differences"]
        self.assertEqual(len(deltas),24)
        self.assertEqual(self.basis["daily_higher"],dict(net=24,gross=24,costs=20,zec=24,others=5))
        self.assertFalse(any(self.basis["ties"].values()))
        for row in deltas.values():
            self.assertEqual(D(row["net"]),D(row["gross"])-D(row["costs"]))
            self.assertEqual(D(row["net"]),D(row["zec"])+D(row["others"]))
        self.assertEqual(self.basis["closest"],"31|binance|200")
        self.assertEqual(D(deltas["31|binance|200"]["net"]),D("0.021886993941"))

    def test_fresh_objects_on_read(self):
        values,details=DLY["assess"]()
        details.clear()
        values["restart"].clear()
        self.assertEqual(DLY["assess"](),(self.counts,self.cases))


if __name__=="__main__":
    unittest.main()
