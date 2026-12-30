"""Synthetic boundary checks. No archive or strategy run."""
import unittest
import hours as m
import impact as p


class Test(unittest.TestCase):
    def test_cross_section(self):
        self.assertEqual([m.support_class(n,k) for n,k in ((0,0),(2,0),(2,1),(2,2),(3,3),(4,3),(5,1),(7,7))],
                         ["no_support","clear","thin","thin","common","shared","isolated","common"])
        with self.assertRaises(ValueError):m.support_class(2,3)

    def test_episodes(self):
        self.assertEqual(list(m.episodes(["clear","common","common","isolated","common","clear"],1,5)),
                         [("common",1,3),("isolated",3,4),("common",4,5)])

    def test_conflicts(self):
        self.assertEqual(m.conflicts([(0,200,0,[]),(10,30,0,[]),(50,60,0,[]),(200,201,0,[]),(210,300,0,[])]),{0,1,2,3})

    def test_no_row_vs_shift(self):
        x=m.History.__new__(m.History)
        x.symbols=tuple("ABCDEF")
        x.n=6
        x.state={q:bytearray(b"AANNAA") for q in x.symbols}
        x.state["C"]=bytearray(b"NNNNAA")
        x.state["D"]=bytearray(b"CCCCCC")
        x.bounds={q:(x.state[q].find(b"A"),x.state[q].rfind(b"A")) for q in x.symbols}
        x.raw={q:bytearray((1,1,0,1,1,1)) for q in x.symbols}
        self.assertEqual(x.detect(2),("common",tuple("ABEF"),tuple("ABEF")))
        self.assertEqual([x.label("B",i) for i in (2,3)],["no_raw_interval","shift_intersects"])
        self.assertEqual(p.interval(x,"A",2),(2,4))
        self.assertFalse(x.stored("D",3))
        self.assertFalse(x.active("C",0))

    def test_rejection_types(self):
        fields=b"0,1,2,1,2,2,0,3,4,1,1,0".split(b",")
        def call(t=0,u=m.MS-1,n=5,overlap=False):
            return m.classify_record((t,u,n,fields),overlap,True)
        self.assertEqual(call(),"valid")
        self.assertEqual(call(n=0),"zero_trades")
        self.assertEqual(call(t=1),"shifted")
        self.assertEqual(call(t=m.MS,u=m.MS-1),"reversed")
        self.assertEqual(call(t=1,overlap=True),"overlap")
        self.assertEqual(call(u=10),"truncated")
        fields[7]=b"0"
        self.assertEqual(call(),"zero_volume")
        fields[7]=b"99"
        self.assertEqual(call(),"inconsistent")

    def test_holding_deduplication(self):
        event=[("case",1,0),("closed","BTC",0,5),("gap","BTC",20,99,101,99,102,"common")]
        r=p.stats(event+event+[("case",0,0),("gap","ETH",4,99,99,99,102,"common")])
        self.assertEqual((r["cases"],r["priced_sale_rows"],r["distinct_sales"],r["blocked_rows"],r["blocked_at_exit"]),(3,2,1,3,1))
        self.assertEqual((r["distinct_gap_hours"],r["distinct_symbol_gap_hours"],r["distinct_positions"]),(1,2,2))
        self.assertEqual(r["scheduled_expiry_inside_same_hole"],3)

    def test_expiry_boundary(self):
        r=p.stats([("case",0,1),("gap","Q",10,12,14,12,14,"common")])
        self.assertEqual((r["blocked_during_hold"],r["scheduled_expiry_inside_same_hole"],r["missed_entry_attempts"]),(1,0,1))


if __name__=="__main__":unittest.main(verbosity=2)
