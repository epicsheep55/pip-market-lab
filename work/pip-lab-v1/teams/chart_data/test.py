"""Offline adversarial checks. All changes are in memory. The input files remain unchanged."""
from copy import deepcopy
from decimal import Decimal as D, localcontext
import json
from pathlib import Path
import re
import runpy
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
B = runpy.run_path(str(HERE / "build.py"))
B["runtime"]()
PANEL = "4ebaa3fb972ce7b4f1a583778cbe012ae32cb2b856ebd07655deb081516b8414"


class PanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = B["load_inputs"]()
        cls.data = B["build"](cls.files)
        cls.panel = (HERE / "Panel.json").read_bytes()
        cls.sample = {}
        for n, k in ((254, "Adaptive"), (241, "blend"), (251, "Split"), (240, "Mix")):
            dates = B["calendar"](n)
            a, b, c = B["read_set"](cls.files, n, False, dates)
            d, e, f = B["read_set"](cls.files, n, True, dates)
            cls.sample[n] = [n, k, a[k], b[k], c[k] if c else None, d[k], e[k] if e else None, f[k] if f else None]

    def reject(self, n, fn, message):
        args = deepcopy(self.sample[n])
        with localcontext() as ctx:
            ctx.prec = 80
            B["verify"](*args)
            fn(args)
            with self.assertRaisesRegex(ValueError, message):
                B["verify"](*args)

    def test_byte_exact_full_rebuild(self):
        self.assertEqual(B["digest"](self.panel), PANEL)
        self.assertEqual((B["encode"](self.data)+"\n").encode("ascii"), self.panel)
        self.assertEqual(json.loads(self.panel, parse_float=D), self.data)

    def test_copy_revision_did_not_change_results(self):
        def financial(data):
            return [(g["id"],g["dates"],g["initial"],s["key"],s["values"],s["drop"],
                     s["closures"],s["fees"],s.get("source_id"))
                    for g in data["studies"] for s in g["series"]]
        old = (HERE / "draft01/Panel.json").read_bytes()
        self.assertEqual(B["digest"](old), "c114f8c8784663cdd82b957f1122552520034226ccbf641503b2b3c55090ce4e")
        self.assertEqual(financial(json.loads(old, parse_float=D)), financial(self.data))

    def test_scope_dates_and_no_price_columns(self):
        expected = {254:(78,10),256:(114,9),241:(126,14),257:(126,8),266:(126,10),251:(78,7),240:(78,4)}
        self.assertEqual(list(self.data), ["studies"])
        self.assertEqual([g["id"] for g in self.data["studies"]],list(expected))
        for g in self.data["studies"]:
            self.assertEqual(set(g), {"id","dates","initial","label","note","series"})
            self.assertEqual(g["initial"],40000)
            self.assertEqual((len(g["dates"]),len(g["series"])),expected[g["id"]])
            self.assertEqual(g["dates"][-1],"2026-06")
            self.assertEqual(len(g["series"]),len({r["key"] for r in g["series"]}))
            for r in g["series"]:
                self.assertEqual(set(r)-{"source_id"},{"key","values","drop","closures","fees","label","asset_note"})
                self.assertTrue(re.fullmatch("[a-z][a-z_0-9]*",r["key"]))
                self.assertEqual(len(r["values"]),len(g["dates"]))
                self.assertTrue(r["asset_note"] and r["label"])
                if "source_id" in r:
                    self.assertEqual((g["id"],r["source_id"]),(251,240))
                    self.assertIn(r["key"],("mix","spy","cash"))

    def test_precision_and_near_tie(self):
        with localcontext() as ctx:
            ctx.prec = 80
            a,b = self.data["studies"][0]["series"][:2]
            self.assertEqual(a["values"][-1],D("123480.557657137004225381029832795"))
            self.assertEqual(a["values"][-1]-b["values"][-1],D("0.440682337116647148873640400"))

    def test_manifest_and_ledger_drift(self):
        original = Path.read_bytes
        for name in ("Inputs.json", "Accounts.csv"):
            def edited(path):
                raw = original(path)
                return raw+b" " if path.name == name else raw
            with patch.object(Path, "read_bytes", edited), self.assertRaisesRegex(ValueError,"Input"):
                B["load_inputs"]()

    def test_chronology_and_eligibility(self):
        dates = B["calendar"](240)
        sample = self.sample[240][3]
        # Construct all four policies on the same date grid for isolated key tests.
        complete = [dict(row, policy=k) for k in ("Mix","Gate","Index","Cash") for row in sample]
        B["select"](240, complete, dates, months=True)
        altered = [
            complete[1:], [complete[0]]+complete, [complete[1],complete[0]]+complete[2:],
            [dict(complete[0],mode="Draw")]+complete[1:], [dict(complete[0],cost="Stress")]+complete[1:],
            [dict(complete[0],span="Early")]+complete[1:],
        ]
        for rows in altered:
            with self.assertRaisesRegex(ValueError,"month"):
                B["select"](240, rows, dates, months=True)

    def test_multiple_accounts(self):
        row = self.sample[240][2]
        with self.assertRaisesRegex(ValueError,"exactly one account"):
            B["select"](240, [row, row], B["calendar"](240))

    def test_bad_csv(self):
        for blob in (b"x,y,x\n1,2,3\n", b"a,b\n1\n", b"a,b\n1,2,3\n"):
            with self.assertRaises(ValueError):
                list(B["records"](blob))

    def test_cash_flow_rejections(self):
        self.reject(254,lambda a:a[3][6].update(paid="0.01"),"payout")
        self.reject(254,lambda a:a[3][6].update(due="0.01"),"pending withdrawal")
        self.reject(241,lambda a:a[3][3].update(opening="40000"),"opening")
        self.reject(240,lambda a:a[3][0].update(closures="1"),"independent closures")
        self.reject(240,lambda a:a[3][0].update(refused="1"),"refusal")
        self.reject(251,lambda a:a[3][30].update(locked="0"),"Core")
        self.reject(254,lambda a:a[3][0].update(basis="0"),"cost basis")
        self.reject(254,lambda a:a[3][0].update(open_pnl="0"),"open gain")
        self.reject(241,lambda a:a[3][0].update(closing="NaN"),"unavailable")
        self.reject(240,lambda a:a[3][0].update(economic="0"),"unavailable")
        self.reject(254,lambda a:a[3][0].update(change="0.01"),"gain")

    def test_daily_risk_and_fees(self):
        self.reject(240,lambda a:a[4].update(drawdown=a[2]["drawdown"]),"independent daily risk")
        self.reject(241,lambda a:a[3][10].update(drawdown="0"),"decreased")
        self.reject(251,lambda a:a[3][32].update(fees="0"),"cumulative charges")
        self.reject(240,lambda a:a[2].update(fees=str(sum(D(m["fees"]) for m in a[3]))),"total fees")
        self.reject(241,lambda a:a[2].update(fees=a[3][-1]["fees"]),"total fees")
        self.reject(251,lambda a:a[2].update(sales="90"),"total sales")

    def test_bad_reproduction(self):
        self.reject(254,lambda a:a[6][25].update(economic="40000"),"independent economic")
        self.reject(240,lambda a:a[7].update(days="2372"),"daily coverage")
        self.reject(251,lambda a:a[5].update(months_16="40000"),"month sixteen")
        self.reject(241,lambda a:a[5].update(drawdown="0"),"independent daily risk")
        files = dict(self.files)
        files["teams/growth_reserve/Monthly.csv"] += b"\n"
        with self.assertRaisesRegex(ValueError, "Reserve comparison"):
            B["read_set"](files,251,True,B["calendar"](251))

    def test_no_partial_sale_inflation(self):
        self.assertEqual(B["verify"](*self.sample[240])["closures"],3)
        self.assertEqual(int(self.sample[240][2]["sales"]),113)
        self.assertEqual(B["verify"](*self.sample[251])["closures"],79)
        with self.assertRaisesRegex(ValueError, "Invalid count"):
            B["count"]("1.5")
        with self.assertRaisesRegex(ValueError, "Non-finite"):
            B["encode"](D("Infinity"))


if __name__=="__main__":
    unittest.main(verbosity=2)
