"""Synthetic controls only until the code seal exists."""
from pathlib import Path
import sys
import unittest
import replay
import markets as m
import panels
from seal import HOLD
sys.path.insert(0,str(HOLD))
import test_extension
sys.path.pop(0)
assert Path(test_extension.__file__)==HOLD/"test_extension.py"
Boundary=test_extension.Boundary


class Receiving:
    def __init__(self):self.rows=[]
    def add(self,row):self.rows.append(row)


class Earlier(unittest.TestCase):
    def test_windows(self):
        for g,review,n,days in (("earlier",2796,26,699),("legacy",5844,56,1461)):
            r=list(m.windows(g))
            self.assertEqual(len(r),n)
            a,b=map(m.epoch,r[0][1:])
            self.assertEqual((b-a)//86400,days)
            self.assertEqual((b-a)//21600,review)
            for category in ("year-","month-"):
                pieces=[(m.epoch(u),m.epoch(v)) for key,u,v in r if key.startswith(category)]
                self.assertEqual((pieces[0][0],pieces[-1][1]),(a,b))
                self.assertTrue(all(left[1]==right[0] for left,right in zip(pieces,pieces[1:])))
        self.assertEqual(len([1 for k,a,b in r if a=="2024-01" and b=="2024-02"]),2)
        self.assertEqual(len([1 for k,a,b in r if k.startswith("phase-")]),2)

    def test_rank_and_cutoff(self):
        self.assertEqual(m.rank([(1,.1),(1,.1),None,(0,2),(1,-.1)]),({0,1,3,4},(0,1)))
        self.assertEqual(m.rank([(1,.1),(.85,.5)])[1],(1,0))
        x=m.History.__new__(m.History)
        x.n=200
        x.valid=[bytearray([1]*x.n)]
        x.buf=bytearray(x.n*m.BAR.size)
        for i,v in ((0,3),(95,6),(167,9),(168,100)):
            m.BAR.pack_into(x.buf,i*m.BAR.size,*([v]*7))
        self.assertEqual(x.inputs(0,168),(2,.5))
        x.valid[0][0]=0
        self.assertIsNone(x.inputs(0,168))

    def test_no_year_reset(self):
        data=Receiving()
        t=dict(entry=m.epoch("2018-12"),exit=m.epoch("2019-01"),net=200)
        row=dict(start="2018-02",end="2020-01",unpriced_at=None,closed_net=200)
        panels.annual(data,{},[t],row)
        self.assertEqual([(v["closed_net"],v["enters_with_position"],v["carries_out"]) for v in data.rows],
                         [(0,0,1),(200,1,0)])
        data=Receiving()
        row.update(unpriced_at=m.epoch("2018-04"),open_entry=m.epoch("2018-04")-3600,closed_net=0)
        panels.annual(data,{},[],row)
        self.assertEqual([v["status"] for v in data.rows],["halted","after_gap"])
        self.assertIsNone(data.rows[-1]["closed_net"])

    def test_idle_missing_and_priced(self):
        x=test_extension.Synthetic()
        self.assertEqual(replay.label(x.run(end=264)[0]),"no_entry")
        self.assertEqual(replay.label(x.run()[0]),"priced")
        for t,expected in ((169,"priced"),(170,"missing_held"),(265,"missing_exit")):
            x=test_extension.Synthetic()
            x.adjust[0,t,0]=0
            self.assertEqual(replay.label(x.run()[0]),expected)
        x=test_extension.Synthetic()
        x.reviews={k:({0,1,2},(0,1)) for k in x.reviews}
        self.assertEqual(replay.label(x.run()[0]),"no_quorum")

    def test_reset_denominators(self):
        data=Receiving()
        cohort=[]
        for i,(r,f) in enumerate(((200,50),(0,None),(-100,-110),(None,10))):
            def path(value):
                return dict(net=value,status="no_signal" if value==0 else "priced",sales=int(bool(value)),
                            extensions=0,continued_positions=0,friction=0,raw=value)
            books={(rule,c,""):path(v) for c in m.engine.COSTS for rule,v in (("renew",r),("fixed",f))}
            holds={(c,n):path(None) for c in m.engine.COSTS for n in ("btc","first")}
            cohort.append((f"2018-0{i+2}",None,books,holds))
        panels.monthly(data,"earlier",cohort)
        row=data.rows[0]
        self.assertEqual((row["total"],row["resolved"],row["unresolved"],row["idle"],row["fixed_pairs"]),(4,3,1,1,2))
        self.assertEqual((row["fixed_difference"],row["remaining_renew_mean"],row["fixed_remaining_difference"]),(80,-50,10))
        self.assertIsNone(row["btc_difference"])


if __name__=="__main__":unittest.main(verbosity=2)
