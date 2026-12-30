from support import *
from types import SimpleNamespace
import unittest

def row(seconds,price=1,mint='a',pool='p',age=0,cycle=None):
    t=seconds+100000
    return SimpleNamespace(at=t,cycle=cycle or int(seconds*10)+1,coin=SimpleNamespace(
        mint=mint,pair=pool,quote_mint='USDC',dex_id='dex',token_program='public',
        observed_at=t-age,price=price))
def assess(rows,end=5000):
    return later(rows[0],end+100000,*pairs(rows))

class Validation(unittest.TestCase):
    def test_summary(self):
        t=statistics([F(-1,2),F(1),F(1,4),F(0)],5)
        self.assertEqual((t['positive'],t['mean'],t['median'],t['lower_positive'],t['upper_positive']),(2,'75/4','25/2','40','60'))
        self.assertEqual(F(t['omit_best']),-F(25,3))
    def test_implicit(self):
        t=statistics([],7)
        self.assertEqual(t['upper_positive'],'100')
        self.assertIsNone(t['omit_best'])
        self.assertIsNone(statistics([],0)['lower_positive'])
        t=statistics([F(1,100),F(1,25),F(7,40),F(0)],4)
        self.assertEqual([t[q]for q in THRESHOLDS],[3,2,1,0])
    def test_exact(self):
        self.assertEqual(assess([row(0),row(899,8),row(900,2),row(901,5)]),('seen',1))
        self.assertEqual(assess([row(0),row(900,10,age=1),row(1199,.5)]),('seen',F(-1,2)))
        self.assertEqual(assess([row(0),row(1200,1.5)]),('absent',None))
        for end,tag in [(1200,'seen'),(1199,'time')]:
            self.assertEqual(assess([row(0),row(901,2)],end)[0],tag)
    def test_same_market(self):
        marks=[row(0),row(900,5,pool='q'),row(911,6,'b'),row(923,5,cycle=1),row(1100,14,age=94),row(1150,.8)]
        self.assertEqual(assess(marks),('seen',-F(1,5)))
        self.assertEqual(assess(marks[:-1]),('absent',None))
    def test_conflicting(self):
        for extra in (row(900,3,cycle=42),row(900,3,cycle=43)):
            self.assertEqual(assess([row(0),row(900,2),extra,row(950,4)])[0],'conflict')
        self.assertEqual(assess([row(0),row(900,2),row(950,5,age=50)]),('seen',1))
    def test_no_lookahead(self):
        seed=row(0)
        original=[seed,row(900,5)]
        for extension in ([row(910,1)],[row(1100,5)],[row(1500,3)]):
            self.assertEqual(assess(original),assess(original+extension))
        self.assertEqual(assess([row(0,0),row(900,3)])[0],'initial')
    def test_cooldown(self):
        s=[row(0),row(500),row(1000,mint='b'),row(1799,pool='r'),row(1800),row(3600)]
        t=episode(s,104000,pairs(s))
        self.assertEqual([t['kept'],t['skipped'],t['price']['eligible']],[4,2,3])
if __name__=='__main__':unittest.main()
