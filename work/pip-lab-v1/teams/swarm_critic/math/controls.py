"""Checks deliberately outside the PIP-232 study widths and priors."""
import unittest,sys,itertools
from pathlib import Path
from decimal import Decimal as D,localcontext
sys.path.insert(0,str(Path(__file__).resolve().parent))
from verify import histogram,then,repeated,critical,positive,binom

class AdverseInputs(unittest.TestCase):
    def test_order(self):
        first=(D(0),D(1),D(1),D(0))
        last=(D(0),D(1),D(0),D(1))
        self.assertEqual(then(first,last),first)
        self.assertEqual(then(last,first),last)
        self.assertEqual(repeated(first,37),first)
        self.assertEqual(then(then(first,last),first),then(first,then(last,first)))
        with self.assertRaises(ValueError):repeated(first,0)

    def test_winner_vs_enumeration(self):
        # 2 tag labels, 4 equally likely private coin states per draw, 3 win levels
        a=[0,0,1,2]
        b=[0,1,2,2]
        tickets=[(k,j) for j,f in enumerate([a,b]) for k in f]
        for n in (1,2,3,4):
            sums=[[0,0] for _ in range(3)]
            for universe in itertools.product(tickets,repeat=n):
                k,j=max(universe,key=lambda kv:kv[0])
                sums[k][j]+=1
            compare=[tuple(D(y)/8**n for y in x) for x in sums]
            with localcontext() as ctx:
                ctx.prec=90
                m=histogram(n,[D(a.count(k))/4 for k in range(3)],[D(b.count(k))/4 for k in range(3)],D('0.5'))
                self.assertEqual(compare,m)

    def test_zero_rule(self):
        # With two equiprobable common signs, require strict excess beyond m=1
        self.assertEqual(positive(63,3,binom(2,1,2)),D('.25'))
        self.assertEqual(positive(63,4,binom(2,1,2)),D(0))
        self.assertEqual(positive(63,1,binom(2,1,2)),D(1))

    def test_family_boundary(self):
        self.assertEqual(critical(1,([19,1],20)),1)
        self.assertEqual(critical(2,([19,1],20)),2)
        self.assertEqual(critical(1,([16,3,1],20)),2)
        self.assertEqual(critical(1,([16,4,0],20)),2)

if __name__=='__main__':unittest.main()
