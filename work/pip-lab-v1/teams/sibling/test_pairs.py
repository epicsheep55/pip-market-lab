"""Boundary controls for sibling coverage, USDC-only accounting and signal chronology."""
import io
import unittest
from zipfile import ZipFile

import bars as b
import model as m
import verify


def line(t, step=300):
    return [str(t*b.UNIT),"2","3","1","2","4",str((t+step)*b.UNIT-1),"8","6","2","4","0"]


def add(x, j, i, o=1, low=None, first=0):
    x.insert(j,m.utc(i),(o,o,o if low is None else low,o,10,2,6),first)


def book(gaps=(), lates=(), stops=(), plunge=()):
    x=b.Book("USDC")
    for i in range(168,241):
        if i in gaps:
            continue
        add(x,0,i,.7 if i in plunge else 1, .84 if i in stops else None, 5 if i in lates else 0)
    add(x,5,169)
    add(x,5,239)
    return x


class Pairs(unittest.TestCase):
    def test_microsecond_clock_and_ignored_slot(self):
        raw=line(b.T0)
        t,v,err=b.parse(raw,300,b.T0,b.END)
        self.assertEqual(t,b.T0)
        self.assertFalse(err)
        raw[0]=str(int(raw[0])//1000)
        with self.assertRaises(ValueError):
            b.parse(raw,300,b.T0,b.END)
        inactive=line(b.T0)
        inactive[1:6]=["99"]*4+["0"]
        inactive[7:11]=["0"]*4
        idle=b.parse(inactive,300,b.T0,b.END)
        self.assertEqual(idle,(b.T0,None,False))
        data=[idle]+[(b.T0+i*300,v,False) for i in range(1,12)]
        self.assertEqual(b.hour(data,300),("sparse",(2,3,1,2,88,66,44),5))
        self.assertEqual(b.hour(data[1:],300)[0],"missing")
        self.assertEqual(b.hour([idle]*12,300)[0],"inactive")

    def test_invalid_values_exclude_hour(self):
        for idx,bad in ((6,"0"),(2,"0"),(7,"NaN"),(10,"9"),(8,"20.5")):
            r=line(b.T0)
            r[idx]=bad
            self.assertEqual(b.hour([b.parse(r,300,b.T0,b.END)]*12,300)[0],"invalid")

    def test_wrong_symbol_duplicate_and_order(self):
        z=io.BytesIO()
        with ZipFile(z,"w") as f:
            f.writestr("x.csv",(",".join(line(b.T0))+"\n")*2)
        for member in ("x.csv","other.csv"):
            with self.assertRaises(ValueError):
                list(b.slots(z.getvalue(),member,300,b.T0,b.END))

    def test_completed_history_only_and_gap(self):
        x=b.Book("USDT")
        for i in range(168):
            if i!=10:
                add(x,0,i)
        self.assertIsNone(x.feature(0,168,m.rules.row))
        add(x,0,10)
        before=x.feature(0,168,m.rules.row)
        self.assertIsNotNone(before)
        add(x,0,168,50)
        self.assertEqual(x.feature(0,168,m.rules.row),before)
        self.assertNotEqual(x.feature(0,169,m.rules.row),before)

    def test_four_required_and_ties(self):
        f=m.rules.row([(1,1,1,1,10,2,6)]*167+[(2,2,2,2,10,2,6)])
        for n,want in [(3,None),(4,0),(7,0)]:
            self.assertEqual(m.rules.pick(1,[f]*n+[None]*(7-n),m.SYMBOLS,50),want)

    def test_separate_quotes(self):
        x=b.Book("USDT")
        with self.assertRaises(ValueError):
            m.scheduled(x,1,168,12,240)
        with self.assertRaises(ValueError):
            m.sale(x,1,168,12,"r1")
        with self.assertRaises(ValueError):
            m.account(x,2,[],168,240,m.CASES[0],"r1")

    def test_entry_clock(self):
        self.assertEqual(m.sale(book(gaps={169}),0,168,12,"r1")[0],"no_entry")
        x=book(lates={169})
        self.assertEqual(m.sale(x,0,168,12,"r1")[0],"time")
        self.assertEqual(m.sale(x,0,168,12,"first_slot")[0],"late_entry")
        self.assertEqual(m.scheduled(x,0,168,12,181)[0],"boundary")

    def test_scheduled_and_held_gaps(self):
        x=book(gaps={174})
        self.assertEqual(m.scheduled(x,0,168,12,240),("all_ontime","on_time","on_time",False))
        self.assertEqual(m.sale(x,0,168,12,"r1"),("missing_hold",174,None))
        late=book(lates={181})
        self.assertEqual(m.sale(late,0,168,12,"first_slot")[0],"late_exit")
        self.assertEqual(m.sale(late,0,168,12,"r1")[0],"time")

    def test_earlier_stop_and_adverse_gap(self):
        self.assertEqual(m.sale(book(stops={170},gaps={171,181}),0,168,12,"first_slot"),("stop",170,.85))
        self.assertEqual(m.sale(book(plunge={172}),0,168,12,"first_slot"),("stop",172,.7))

    def test_overlap_and_unknown_exit(self):
        z,trades=m.account(book(stops={174}),2,[(168,0),(174,0),(180,0)],168,240,m.CASES[0],"r1")
        self.assertEqual(z["counts"]["busy"],1)
        self.assertEqual(len(trades),2)
        z,trades=m.account(book(gaps={172}),2,[(168,0),(180,0)],168,240,m.CASES[0],"r1")
        self.assertEqual(trades,[])
        self.assertIsNone(z["end"])
        self.assertIsNone(z["net"])
        self.assertIsNone(z["no_best"])

    def test_fees_and_limit(self):
        z,trades=m.account(book(),2,[(168,0)],168,240,m.CASES[0],"r1")
        self.assertEqual(trades[0][5],620000)
        self.assertEqual(z["net"],-8678)
        self.assertEqual(m.sim.position(4_261_000,3100),0)
        self.assertEqual(m.sim.position(4_262_000,3100),420000)

    def test_real_ledger(self):
        actual=verify.audit()
        self.assertEqual(actual["choices"]["all_added"]["timely_continuous"],545)
        self.assertEqual(actual["choices"]["all_added_needs_expansion"]["timely_continuous"],133)
        self.assertEqual(actual["accounts"]["later_usdt_r1_standard"]["unresolved"],9)
        self.assertEqual(actual["accounts"]["later_usdc_r1_standard"]["unresolved"],5)


if __name__=="__main__":
    unittest.main()
