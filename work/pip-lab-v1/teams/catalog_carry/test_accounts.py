"""Synthetic counterexamples and exact accounting checks. No source reads."""
from fractions import Fraction as F
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import accounts as a
from independent import fixtures, rebuild


def example(targets=((1,2,3,4,5),), prices=None):
    """All ranks within 100. Ties break by ID. Unselected rows still give an exit mark."""
    data = dict(slots=list(a.SLOTS), visits=[], halted=None)
    for t, slot in enumerate(a.SLOTS):
        selected = targets[min(t, len(targets)-1)]
        rows = [dict(id=str(i), symbol=f"T{i}", slug=f"x{i}", rank=i, active=True,
                     price=str((prices or {}).get((t,i),100)), h="1" if i in selected else "0",
                     d="1", w="1", cap="100000000", volume="10000000", page=0)
                for i in range(1,11)]
        picks = {k: [str(i) for i in sorted(selected)] for k in a.ARMS}
        data["visits"].append(dict(rows=rows, slot=slot, status="complete", screen=dict(picks=picks)))
    return data


def result(h):
    output = a.study(h)
    check = rebuild.check(h, output["summary"])
    assert check["accounts"] == 30 and check["verdict"] == "agree"
    return output


class Tests(unittest.TestCase):
    def test_exact_rounding(self):
        for numerator, expected in ((1,"0.000000"), (3,"0.000002"), (-5,"-0.000002"), (7,"0.000004")):
            self.assertEqual(a.money(F(numerator, 2_000_000)), expected)
        self.assertIsNone(a.money(None))
        with self.assertRaises(ValueError):
            a.money(1.5)

    def test_flat_price_repeated(self):
        out = result(example())
        for b in a.COSTS:
            f = F(b,10_000)
            factor = (1-f)/(1+f)
            x = out["summary"]["broad"][str(b)]
            c, r = x["carry"], x["reset"]
            self.assertEqual(c["end"],a.money(3100*factor))
            self.assertEqual(r["end"],a.money(3100*factor**11))
            self.assertEqual((c["sales"],r["sales"],r["repeats"]), (5,55,50))
            self.assertEqual(x["hold"],c)
            self.assertEqual(x["reserve"]["end"],a.money(600+2500*factor))
            self.assertEqual(x["matched"]["end"],a.money(600+2500*factor-50*2*f*500/(1+f)))
            effects = out["effects"]["broad"][str(b)]
            self.assertFalse(effects["beats_cash"])
            self.assertEqual(effects["verdict"], "advantage")
            self.assertEqual(effects["drift"]["different_units"],50)
            self.assertEqual(effects["drift"]["maximum_weight_gap_percentage_points"],"0.000000")
            self.assertIsNone(effects["deletion"]["omitted"])

    def test_partial_slots_pool_only(self):
        h = example(((1,2),(1,3,4,5)), {(1,1):1000,(1,2):250})
        out = result(h)
        opening, second = out["ledgers"]["broad"]["20"]["carry"][:2]
        self.assertEqual((len(opening["bought"]),opening["idle_cash"]), (2,"1860.000000"))
        self.assertEqual(second["retained_without_sale"],["1"])
        ticket = (1860 + F(620)*F(250,100)*F(998,1002))/4
        self.assertEqual([b["all_in"] for b in second["bought"]],[a.money(ticket)]*3)
        self.assertEqual(second["idle_cash"],a.money(ticket))
        self.assertEqual(second["sold"][0]["id"],"2")

    def test_last_visit_no_new_entries(self):
        out = result(example([()] * 11 + [(1,)]))
        for scenario in out["summary"]["broad"]["50"].values():
            self.assertEqual((scenario["sales"],scenario["net"]), (0,"0.000000"))
        self.assertEqual(out["effects"]["broad"]["50"]["verdict"],"uninformative")

    def test_no_renewals_same_as_reset(self):
        out = result(example([(1,2) if t%2 else (3,4) for t in range(12)]))
        x = out["summary"]["core"]["50"]
        self.assertEqual(x["carry"],x["reset"])
        self.assertEqual(x["reserve"],x["matched"])
        self.assertEqual(out["effects"]["core"]["50"]["verdict"],"uninformative")
        cov = out["coverage"]["core"]
        self.assertEqual((cov["changed_sets"],cov["distinct_sets"],cov["repeated_cells"]), (10,2,0))

    def test_full_idle_exit_then_reentry(self):
        out = result(example(((1,),(),(1,))))
        led = out["ledgers"]["broad"]["20"]["carry"]
        self.assertEqual((led[1]["sold"][0]["opened"],led[11]["sold"][0]["opened"]), ("0040","0440"))
        self.assertEqual(led[1]["held_reference_value"],"0.000000")
        self.assertEqual(out["summary"]["broad"]["20"]["carry"]["sales"],2)

    def test_reorders_dont_turn_over(self):
        h = example(((1,2),))
        h["visits"][2]["rows"][1]["volume"] = "12000000"
        for key in a.ARMS:
            h["visits"][2]["screen"]["picks"][key].reverse()
        out = result(h)
        c = out["coverage"]["broad"]
        self.assertEqual((c["reorders_only"], c["changed_sets"],c["repeated_cells"]),(2,0,20))
        self.assertEqual(out["summary"]["broad"]["20"]["carry"]["buys"],2)

    def test_saved_charges_can_lose(self):
        o = result(example(prices={(1,1):500}))
        e = o["effects"]["broad"]["20"]
        self.assertGreater(F(e["charges_saved"]),0)
        self.assertLess(F(e["net_advantage"]),0)
        self.assertEqual(e["verdict"],"no advantage")
        self.assertGreater(F(e["drift"]["maximum_weight_gap_percentage_points"]),0)

    def test_matching_reserve_is_finite(self):
        h = example(prices={(1,1):15_000})
        o = result(h)
        x, e = o["summary"]["core"],o["effects"]["core"]
        self.assertEqual(x["20"]["matched"]["state"],"complete")
        self.assertEqual(x["50"]["matched"],dict(state="shortfall",slot="0240",end=None,net=None))
        self.assertEqual(x["50"]["reserve"]["state"],"complete")
        self.assertIsNone(e["50"]["matched_control"]["difference"])
        self.assertEqual(x["50"]["carry"]["state"],"complete")

    def test_exactly_funded_renewal_allowed(self):
        out = result(example([(1,),(1,),()],{(1,1):12060}))
        pair = out["effects"]["core"]["50"]["matched_control"]
        self.assertEqual(pair["reserve_left"],"0.000000")
        self.assertEqual(pair["difference"],"600.000000")

    def test_best_name_deleted_with_no_replacement(self):
        out = result(example(prices={(11,1):105,(11,2):105}))
        x = out["effects"]["broad"]["20"]["deletion"]
        self.assertEqual(x["omitted"], "1")
        self.assertEqual(x["cases"]["carry"]["buys"],4)
        self.assertEqual(x["cases"]["reset"]["buys"],44)
        self.assertNotIn("1",x["cases"]["hold"]["by_id"])

    def test_eligibility_not_required_for_exit(self):
        h = example(((1,),()))
        for visit in h["visits"][1:]:
            visit["rows"][0].update(h=None,d=None,volume=None,cap=None,w=None)
        x = result(h)["summary"]["broad"]["20"]
        self.assertEqual((x["carry"]["sales"],x["hold"]["sales"]),(1,1))

    def test_broken_marks_and_ambiguities(self):
        for row,changes,why in [(0,{"active":False},"missing"),(0,{"price":None},"missing"),
                (0,{"price":"0"},"missing"),(0,{"rank":None},"missing"),(0,{"symbol":None},"missing"),
                (0,{"slug":"different"},"changed"),(0,{"symbol":"OTHER"},"changed"),
                (1,{"id":"1"},"missing"),(1,{"symbol":"T1"},"missing"),(1,{"rank":1},"missing")]:
            with self.subTest(changes=changes):
                h = example(((1,),()))
                h["visits"][1]["rows"][row].update(changes)
                o = result(h)
                case = o["summary"]["liquid"]["50"]["carry"]
                self.assertEqual(case,dict(state=why,slot="0240",end=None,net=None))
                self.assertIsNone(o["effects"]["liquid"]["50"]["net_advantage"])
                self.assertEqual(o["coverage"]["liquid"][why],1)

    def test_passive_missing_after_active_exit(self):
        h = example(((1,),(2,)))
        h["visits"][2]["rows"][0].update(price=None)
        o = result(h)
        x = o["summary"]["broad"]["20"]
        self.assertEqual(x["hold"]["state"],"missing")
        self.assertEqual(x["carry"]["state"],"complete")
        self.assertIsNone(o["effects"]["broad"]["20"]["beats_hold"])

    def test_no_skips_or_idle_substitution(self):
        for t in (0,4,11):
            for state in (None,"unknown"):
                with self.subTest(t=t,state=state):
                    h = example(((),))
                    if state is None:
                        h["visits"][t] = None
                    else:
                        h["visits"][t]["status"] = state
                    o = result(h)
                    for case in o["summary"]["core"]["50"].values():
                        self.assertEqual(case,dict(state="unknown",slot=a.SLOTS[t],end=None,net=None))
                    self.assertEqual(o["effects"]["core"]["50"]["verdict"],"unknown")

    def test_incomplete_final_exit(self):
        h = example([(1,)]*11+[()])
        h["visits"][11]["rows"][0]["price"] = None
        o = result(h)
        self.assertEqual(o["summary"]["core"]["50"]["reset"]["slot"],"2240")
        self.assertEqual(o["coverage"]["core"]["priced"],10)
        self.assertEqual(o["coverage"]["core"]["missing"],1)

    def test_calendar_and_forged_targets(self):
        h = example()
        h["slots"][0] = "0140"
        with self.assertRaises(ValueError):
            a.study(h)
        h = example()
        h["visits"][0]["screen"]["picks"]["broad"] = ["1","1"]
        with self.assertRaises(ValueError):
            a.study(h)
        h = example()
        h["visits"][1]["screen"]["picks"]["core"].reverse()
        with self.assertRaises(rebuild.Mismatch):
            result(h)

    def test_independent_full_fixture(self):
        h = fixtures.sample()
        s = result(h)
        self.assertEqual(s["coverage"]["broad"]["known_decisions"],11)
        self.assertNotEqual(s["summary"]["broad"],s["summary"]["core"])
        s["summary"]["broad"]["20"]["carry"]["net"] = "0.000000"
        with self.assertRaises(rebuild.Mismatch):
            rebuild.check(h,s["summary"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
