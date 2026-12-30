"""Only synthetic normalized rows and synthetic in-memory histories. No observation reads."""
from copy import deepcopy
from fractions import Fraction as Q
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import finish
sys.addaudithook(finish.offline)


def prevent_observations(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(str(args[0]))
        if path.parent.name == "broad_catalog" and path.suffix == ".json":
            raise RuntimeError("synthetic_only")


sys.addaudithook(prevent_observations)
import calc
import report
source = finish.source_modules()
model = source.model


def row(i, price=100, **changes):
    fields = dict(id=str(i), rank=i, symbol=f"SYN{i}", slug=f"syn-{i}", price=str(price),
                  active=True, page=0, cap="100000000", volume="10000000", h="1", d="1", w="2")
    fields.update(changes)
    return fields


def visit(*rows):
    return {"status":"complete", "rows":list(rows)}


def series(visits, slots=None):
    slots = slots or [f"{i*2:02d}40" for i in range(len(visits))]
    history = {"slots":slots, "visits":visits}
    pairs = {slots[i]+"-"+slots[i+1]:model.compare(v, visits[i+1])
             for i,v in enumerate(visits[:-1])}
    return history, {"pairs":pairs}


def analyze(*visits):
    return calc.evaluate(*series(list(visits)))


def full_visit(slot, scale):
    # Synthetic 20-page visits. Only the first three and four farther ranks qualify.
    rows = [row(i, price=100+scale*(i % 8), page=(i-1)//100,
                h="1" if i in (1,2,3,101,102,103,104) else "0") for i in range(1,2001)]
    t = source.run.clock(slot) + 600
    pages = []
    for j in range(20):
        sent = t+2000*j
        pages.append(dict(start=100*j, count=100, total=2200, next=(j+1)*100, sent=sent,
                          received=sent+300, bytes=1200, sync=sent, hash="e"*64))
    return dict(slot=slot, begin=t, finish=t+39000, pages=pages, rows=rows, attempted=20,
                status="complete", halted=None, screen=model.screen(rows))


class Methods(unittest.TestCase):
    def test_costs_and_break_even(self):
        for b in (20,50):
            r = Q(10000+b, 10000-b)
            self.assertEqual(calc.net(r,b), 0)
            self.assertEqual(calc.rate(5*r,5), b)
            self.assertEqual(calc.net(Q(1),b), -Q(2*620*b,10000+b))
            data = analyze(visit(row(1,10000-b)),visit(row(1,10000+b)))
            fair = data["full_calendar"][str(b)]["outcomes"]["core"]
            self.assertEqual(fair["forced"]["net"], "0.000000")
            self.assertEqual(fair["cash"]["tickets"], 0)
            self.assertEqual(fair["cash"]["break_even_bp"], None)
        self.assertLess(calc.rate(Q(95,100),1), 0)
        self.assertEqual([calc.fmt(Q(i,2_000_000)) for i in (1,3,-1,-3)],
                         ["0.000000","0.000002","0.000000","-0.000002"])

    def test_same_count_compulsory_and_cash(self):
        a = visit(row(1), row(101))
        b = visit(row(1,104), row(101,70))
        s = analyze(a,b)["full_calendar"]["50"]
        self.assertEqual(s["breadth"]["forced"]["same_count"], "0.000000")
        self.assertEqual(s["positive_forced_room"], False)
        self.assertEqual(s["ranked_joint_test"], False)
        self.assertLess(Q(s["breadth"]["forced"]["extra_slots"]), 0)
        self.assertEqual(s["breadth"]["cash"]["extra_slots"], "0.000000")
        self.assertEqual(s["outcomes"]["broad"]["cash"]["skipped"], 1)
        self.assertEqual(s["outcomes"]["matched"]["cash"]["tickets"], 1)

    def test_favorable_oracle_failed_ranking(self):
        s = analyze(visit(row(1),row(101)),visit(row(1,91),row(101,120)))["full_calendar"]["50"]
        self.assertTrue(s["positive_forced_room"])
        self.assertFalse(s["ranked_joint_test"])
        self.assertEqual(s["outcomes"]["matched"]["forced"]["new_vs_ranked"], 1)
        self.assertEqual(s["outcomes"]["matched"]["forced"]["outside_100"], 1)
        self.assertEqual(s["breadth"]["ranked"]["same_count"], "0.000000")

    def test_feasible_joint_comparison(self):
        s = analyze(visit(row(1),row(101,w="6")),visit(row(1,91),row(101,120)))
        self.assertTrue(s["full_calendar"]["50"]["ranked_joint_test"])
        self.assertIn("beat cash, narrow", report.result_line(s))

    def test_return_ties_bounds_and_numeric_order(self):
        a = visit(row(100),row(102),row(2),row(1,rank=101))
        b = visit(row(100,106),row(102,110),row(2,106),row(1,106,rank=101))
        frame = calc.pair(a,b)
        s = frame["cases"]["matched"]
        picks = s["fees"][50]["forced"]
        self.assertEqual(picks, ("102","1"))
        self.assertEqual(s["selected"], ("1","2"))
        bounds = calc.tie_bounds(s,picks,frame["extra"])
        self.assertEqual((bounds["cut_tie"], bounds["low"],bounds["outside"],bounds["high"]),
                         (True,1,2,2))
        stats = analyze(a,b)["full_calendar"]["50"]
        self.assertEqual(stats["outcomes"]["matched"]["cash"]["outside_range"], [1,2])

    def test_tied_ranges_and_expectations_by_enumeration(self):
        for n in range(1,8):
            for nc in range(n+1):
                ids = list(range(1,nc+1)) + list(range(101,101+n-nc))
                a = visit(*(row(i) for i in ids))
                b = visit(*(row(i, [97,102,102,104][j%4]) for j,i in enumerate(ids)))
                frame = calc.pair(a,b)
                for key, c in frame["cases"].items():
                    for bp, line in c["fees"].items():
                        nets = {i:calc.net(r,bp) for i,r in c["ratios"].items()}
                        baskets = list(combinations(nets, c["k"]))
                        vals = [sum(nets[i] for i in group) for group in baskets]
                        self.assertEqual(max(vals),line["forced_net"])
                        self.assertEqual(Q(sum(vals),len(vals)),line["uniform"])
                        bounds = calc.tie_bounds(c,line["forced"],frame["extra"])
                        counts = [len(set(group)&frame["extra"]) for group,v in zip(baskets,vals)
                                  if v == max(vals)]
                        self.assertEqual((bounds["low"],bounds["high"]),(min(counts),max(counts)))

    def test_unknown_endpoints_and_no_bridging(self):
        first = visit(row(1))
        last = visit(row(1,130))
        for missing in (None, dict(status="unknown",rows=[row(1,115)])):
            data = analyze(first, missing, last)
            self.assertIsNone(data["full_calendar"])
            self.assertEqual(data["complete_pairs"],0)
            self.assertEqual(data["excluded"],["0040-0240","0240-0440"])
            self.assertIsNone(data["common_complete"]["50"])
            self.assertIsNone(data["periods"][0]["cases"]["core"]["fees"]["50"]["ranked"])
            self.assertIsNone(data["periods"][1]["cases"]["broad"]["eligible"])
            self.assertIn("unknown", report.result_line(data))

    def test_incomplete_nonselected_eligible_and_priced_subset(self):
        first = visit(*(row(i) for i in (1,2,3,4,5,101)))
        next_five = visit(*(row(i,110) for i in range(1,6)))
        later = visit(*(row(i,115) for i in range(1,6)))
        data = analyze(first,next_five,later)
        earlier = data["periods"][0]["cases"]["broad"]
        self.assertEqual(earlier["state"],"incomplete")
        self.assertEqual(earlier["outcomes"], {"matched":5,"absent":1})
        self.assertEqual(data["complete_pairs"],1)
        self.assertEqual(data["ranked_only"]["broad"]["pairs"],2)
        self.assertIsNone(data["full_calendar"])
        self.assertIsNone(earlier["fees"]["50"]["cash"])
        self.assertIsNone(earlier["fees"]["50"]["uniform"])
        self.assertEqual(earlier["fees"]["50"]["observed_subset_only"],
                         earlier["fees"]["50"]["ranked"])
        self.assertIsNotNone(data["ranked_only"]["broad"]["full_net"]["50"])
        self.assertIn("observed subset",report.render(data,{"seal":"x","final":"y"}))

    def test_entry_exit_and_unavailable_reasons(self):
        start = visit(*(row(i) for i in range(1,11)))
        end = visit(row(1,111,h=None,volume=None,rank=200),
                    row(2,slug="different"),row(3,active=False),row(4,price="0"),
                    row(5),row(5,rank=70),row(6),row(120,symbol="SYN6"),
                    row(7),row(10,rank=7),row(8,symbol=None))
        expected = {"1":"matched","2":"changed","3":"inactive","4":"price","5":"duplicate",
                    "6":"collision","7":"rank","8":"identity","9":"absent","10":"rank"}
        self.assertEqual(calc.pair(start,end)["reasons"],expected)
        data = analyze(start,end)
        self.assertIsNone(data["ranked_only"]["broad"]["full_net"]["20"])
        self.assertIsNone(data["full_calendar"])
        self.assertEqual(data["periods"][0]["cases"]["core"]["chosen_priced"],1)

    def test_null_selection_and_missing_outside(self):
        first = visit(row(101))
        for second in (visit(row(101,130)), visit()):
            data = analyze(first,second)
            if second["rows"]:
                self.assertIsNone(data["full_calendar"]["20"]["positive_forced_room"])
                self.assertEqual(data["full_calendar"]["20"]["active_pairs"],0)
                self.assertIn("no active",report.result_line(data))
            else:
                self.assertIsNone(data["full_calendar"])
                self.assertEqual(data["periods"][0]["cases"]["matched"]["state"], "incomplete")
                self.assertIsNone(data["periods"][0]["cases"]["broad"]["fees"]["20"]["observed_subset_only"])

    def test_concentration_and_opening_criteria(self):
        data = analyze(visit(row(1), row(2), row(3,cap="99999999"), row(4,d="0.24")),
                       visit(row(1,120), row(2,115)), visit(row(1,144),row(2,110)))
        s = data["full_calendar"]["20"]["outcomes"]["core"]["ranked"]
        self.assertEqual(s["tickets"],4)
        self.assertEqual(s["identity"]["repeated_triples"],2)
        self.assertEqual(s["concentration"]["appearances_removed"],2)
        self.assertEqual(s["concentration"]["after_removal"],
                         calc.fmt(calc.net(Q(115,100),20) + calc.net(Q(110,115),20)))
        self.assertEqual(calc.concentration([{"9":Q(-1)}])["contributor_removed"],False)
        self.assertEqual(calc.concentration([{"9":Q(1),"10":Q(2)},{"9":Q(1)}])["appearances_removed"],2)

    def test_original_mismatch_is_blocking(self):
        h, original = series([visit(row(1)),visit(row(1,101))])
        original["pairs"]["0040-0240"]["core"]["net20"] = "0.000000"
        with self.assertRaisesRegex(ValueError,"source_ranked"):
            calc.evaluate(h,original)

    def test_exact_pre_rounding_comparison(self):
        a,b = visit(row(1), row(101)),visit(row(1,100),row(101,"100.0000000001"))
        s = analyze(a,b)["full_calendar"]["20"]
        self.assertEqual(s["breadth"]["forced"]["same_count"],"0.000000")
        self.assertTrue(s["positive_forced_room"])
        self.assertIn("below $0.000001",report.result_line(analyze(a,b)))

    def test_split_coverage_and_report_counts(self):
        data = analyze(visit(row(1,9950),row(101),row(102)),
                       visit(row(1,10050),row(101,110),row(102,95)))
        s = data["full_calendar"]["50"]
        self.assertEqual(s["outcomes"]["broad"]["eligible_after_cost"],
                         dict(positive=1,zero=1,negative=1))
        self.assertEqual(s["ranked_controls"],dict(cash=False,narrow=False,uniform=False))


class OfflineIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        slots = ["0040","0240"]
        obs = [full_visit(slot,i) for i,slot in enumerate(slots)]
        cls.h = dict(slots=slots,visits=obs,head="a"*64, schedule="b"*64, halted=None)
        for v in obs:
            source.run.check_read(v)
        cls.saved = source.analyze(cls.h,2)
        # Replace the PIP-236 disk reader with a synthetic state and a separate local namespace.
        cls.fake = SimpleNamespace(run=SimpleNamespace(history=lambda:cls.h),
                                   ledger=source.ledger, analyze=source.analyze, encode=source.encode)

    def test_reconstruction_and_aggregate_privacy(self):
        h = finish.rebuild(self.fake,self.saved,"a"*64,"c"*64,"b"*64,"c"*64)
        raw, md = finish.results(h,self.saved,{"seal":"x","final":"y"})
        obj = json.loads(raw)["evidence"]
        self.assertTrue(obj["independent_agreement"])
        self.assertEqual(obj["complete_pairs"],1)
        self.assertEqual(obj["periods"][0]["cases"]["broad"]["eligible"],7)
        self.assertEqual(obj["periods"][0]["cases"]["core"]["eligible"],3)
        for data in (raw,md):
            self.assertIn(report.ATTR.encode(),data)
            for private in (b'"price"',b'"symbol"',b'"slug"',b'"id"',b'"ratios"',b"SYN1",b"syn-"):
                self.assertNotIn(private,data)
        self.assertEqual((raw,md),finish.results(h,self.saved,{"seal":"x","final":"y"}))
        # Review only invented output in memory, never save a result from this test.
        self.assertIn("Wide at K",md.decode())

    def test_changed_final_and_incorrect_heads_are_rejected(self):
        damaged = deepcopy(self.saved)
        damaged["summary"]["broad"]["slots"] += 1
        with self.assertRaisesRegex(RuntimeError,"final_mismatch"):
            finish.rebuild(self.fake,damaged,"a"*64,"c"*64,"b"*64,"c"*64)
        for x in ("head","schedule","independent_agreement"):
            damaged = deepcopy(self.saved)
            damaged[x] = None
            with self.assertRaisesRegex(RuntimeError,"source_pin"):
                finish.rebuild(self.fake,damaged,"a"*64,"c"*64,"b"*64,"c"*64)
        with self.assertRaisesRegex(RuntimeError,"source_pin"):
            finish.rebuild(self.fake,self.saved,"a"*64,"d"*64,"b"*64,"c"*64)

    def test_finalizer_never_overwrites(self):
        with TemporaryDirectory(dir=HERE) as temp:
            root = Path(temp)
            first = finish.write_once(root,"unit.txt",b"synthetic")
            self.assertEqual(finish.write_once(root,"unit.txt",b"synthetic"),first)
            with self.assertRaisesRegex(RuntimeError,"existing_file_differs"):
                finish.write_once(root,"unit.txt",b"changed")

    def test_operator_gate_uses_only_in_memory_invented_records(self):
        fake = SimpleNamespace(run=SimpleNamespace(history=lambda:self.h, parse=source.run.parse),
                               ledger=source.ledger, analyze=source.analyze, encode=source.encode)
        original = source.encode(self.saved)
        files = {"Final.json":original, "Visit-0040.json":b"invented"}
        paths = []
        def local(root, name):
            self.assertEqual(root,finish.SOURCE)
            paths.append(name)
            return files[name]
        with (patch.object(finish,"read",local), patch.object(finish,"source_modules",lambda:fake),
              patch.object(finish,"SCHEDULE",self.h["schedule"]),
              patch.object(finish,"FIRST",finish.sha(b"invented")),
              patch.object(finish,"datetime") as clock):
            clock.now.return_value = finish.DEADLINE
            with self.assertRaisesRegex(RuntimeError,"before_2241"):
                finish.load_final(self.h["head"])
            self.assertFalse(paths)
            clock.now.return_value = finish.EARLIEST
            with self.assertRaisesRegex(RuntimeError,"final_head"):
                finish.load_final("0"*64)
            self.assertEqual(paths,["Final.json"])
            paths.clear()
            h, saved, digest = finish.load_final(self.h["head"])
            self.assertEqual(paths,["Final.json","Visit-0040.json"])
            self.assertEqual((h,saved,digest),(self.h,self.saved,finish.sha(original)))

    def test_external_actions_denied(self):
        for name in ("socket.connect","socket.getaddrinfo","subprocess.Popen","os.system"):
            with self.assertRaisesRegex(RuntimeError,"external_access_disabled"):
                finish.offline(name, ())


if __name__ == "__main__":
    source.run.isolated()
    print("Python",sys.version.split()[0], "PIP-290 invented records only",flush=True)
    unittest.main(verbosity=2)
