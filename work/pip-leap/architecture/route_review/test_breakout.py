from breakout import *
from test_review import c
import unittest
class Auxiliary(unittest.TestCase):
    def test_overlap(self):
        for side in ('entry','exit'):
            for x in r.UNSUPPORTED:
                s=side+' '+x+' · Impact 2.71% exceeds the 1% cap'
                self.assertEqual(outcome(c(s),'quote'),'overlap_'+side)
                for k in (s+'!',s.replace('2.71','1.00'),s.replace(' · ',' : '),s.replace(x,'other')):
                    self.assertEqual(outcome(c(k),'quote'),'unclassified')
            self.assertEqual(outcome(c(side+' route misses audited pool'),'quote'),'other_pool_'+side)
            self.assertEqual(outcome(c(side+' partial or inconsistent route'),'quote'),'inconsistent_'+side)
    def test_exact(self):
        for text,tag in r.EARLY.items():
            self.assertEqual(outcome(c(text),'quote'),'skip_'+tag)
        for cause,tag in [('impact','full_impact'),('unresolved','other_complete'),('round_trip','cost'),('yes','accepted')]:
            self.assertEqual(outcome(c('verified',True),cause),tag)
    def test_mixed(self):
        from types import SimpleNamespace
        rows=[];reasons={}
        for i in range(256):
            voices=[a for j,a in enumerate(RESEARCH[:-1]) if i&(1<<j)]+[MACRO]
            coin=c('verified',True)
            coin.mint='example'
            item=SimpleNamespace(cycle=i,at=123,coin=coin,signals=voices)
            reasons[(i,coin.mint)]={}
            rows.append(item)
        tally=summarize(rows,reasons)
        x=r.compute(rows,reasons)
        self.assertEqual(csum(tally['signals']),64)
        self.assertEqual(csum(tally['permitted']),64)
        self.assertEqual(reconcile(tally,dict(groups=x,total=256)),128)
        tally['outcome']['accepted']['checks']+=1
        with self.assertRaises(ValueError):reconcile(tally,dict(groups=x,total=256))
if __name__=='__main__':unittest.main()
