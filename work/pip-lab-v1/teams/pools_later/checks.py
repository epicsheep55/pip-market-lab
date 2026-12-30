"""Boundary conditions for the unchanged strategy and shifted archive clock."""
from pathlib import Path
from datetime import UTC,datetime
from types import SimpleNamespace
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import later as s
p=s.p

def tick(j,net=620000,num=620000):
    return p.Exit(second=j*60,spot_num=num,spot_den=1,proceeds=net+5200,fee=5200)
def timeline():
    return [tick(j) for j in range(16)]

class Tests(unittest.TestCase):
    def test_boundaries(self):
        for name,enter,last in (("opening","00:33:05","00:49:05"),("late","23:43:05","23:59:05")):
            start,boundary,end,marks=s.clock(name)
            show=lambda t:datetime.fromtimestamp(t,UTC).strftime("%H:%M:%S")
            self.assertEqual((show(boundary+5),show(end)),(enter,last))
            self.assertEqual(len(marks),16)
            self.assertEqual(end-start,1265)
            self.assertEqual(start-(s.SOURCES[name]+1265),115)
            self.assertEqual(s.SOURCES[name]+2700-end,55)
            old=set(range(s.SOURCES[name],s.SOURCES[name]+1265))
            self.assertFalse(old.intersection(range(start,end)))
    def test_ranking(self):
        rank=s.Ranking(500)
        for j in range(5):
            for k,n in [("a",6),("b",5),("c",4),("d",3),("e",2),("f",10 if j!=4 else 0)]:
                for i in range(n):
                    event=SimpleNamespace(ts=500+60*j,slot=j*10+i,pool=k,idx=i,
                                          mint="a" if k=="b" else k,token_2022=True)
                    rank.add(event)
                    rank.add(event)
        picks,counts=rank.finish()
        self.assertEqual(picks,["a","c","d"])
        self.assertEqual(counts["all_five"],5)
        self.assertIsNone(counts["old_rank"])
    def test_repeated_starts(self):
        items=dict(opening=[(["B","A"],[]),(["W","A"],[])],late=[(["C","D"],[]),(["A","E"],[])])
        result=s.describe(items,0)
        self.assertEqual((result["prior_repeated_distinct"],result["prior_repeated_starts"],result["common"]),(1,2,1))
    def test_unusable_entries(self):
        rows=[dict(rank=r,modern=True,records=[(None,"event_exception")]*16) for r in (1,2,3)]
        v=SimpleNamespace(Snapshot=object)
        class Snap:
            pass
        v.Snapshot=Snap
        v.passive=lambda *args:0
        scenario=s.settle(rows,[100000000]*16,v,"new",75)
        self.assertEqual(scenario["cases"][0]["clock"]["ledger"]["declined"],3)
        self.assertIsNone(scenario["cases"][0]["advantage"]["total_advantage"])
        estimate=s.dated(rows,v,104310000,75,2575)
        self.assertTrue(all(t["bridge_needed"] for t in estimate["attempts"]))
        self.assertEqual(estimate["bought"],0)
        reverse=s.immediate(rows[0],v,104310000,75,[scenario,dict(scenario,setup="reuse")])
        self.assertEqual(reverse["post_buy"]["state"],"no_entry")
    def test_unresolved_decision(self):
        seq=timeline()
        seq[1]="absent"
        seq[2]=tick(2,650000)
        self.assertEqual(p.follow(625000,seq,"strict","separate")["status"],"unresolved_check")
        self.assertEqual(p.follow(625000,seq,"observed","separate")["due"],4)
    def test_binding_instruction(self):
        seq=timeline()
        seq[2]=tick(2,625001)
        seq[3]="absent"
        seq[4]=tick(4,500000)
        self.assertEqual(p.follow(625000,seq,"strict","separate")["change"],-125000)
        seq[4]="reserve"
        self.assertEqual(p.follow(625000,seq,"observed","separate")["status"],"unresolved_sale")
    def test_stop_first(self):
        seq=timeline()
        seq[1]=tick(1,650000,531250)
        for rule in ("clock","separate"):
            out=p.follow(625000,seq,"strict",rule)
            self.assertEqual((out["reason"],out["due"]),("stop",3))
    def test_deadline(self):
        seq=timeline()
        seq[14]=tick(14,650000)
        seq[15]="absent"
        for kind in ("strict","observed"):
            for rule in ("clock","separate"):
                out=p.follow(625000,seq,kind,rule)
                self.assertEqual(out["status"],"unresolved_sale")
                self.assertIsNone(out["change"])

if __name__=="__main__":
    unittest.main()
