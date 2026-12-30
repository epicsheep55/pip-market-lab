"""No financial inputs, real market values or wallet activity."""
from compare import *
import unittest
A=o.BASE
def row(j,t,name,price=1,approved=True,delay=0):
    return dict(at=A+t+delay,time=A+t,cycle=j,pool=(name,),price=price,history=True,yes=c.REQUIRED if approved else c.RISKS,approved=False)
def times(a=0,b=0):
    return [row(1,0,'A'),row(1,0,'B',approved=False),row(2,90,'A'),row(3,90+a,'B'),
            row(4,1150,'A',1.13),row(5,1150+b,'B',1.03),row(6,3100,'A',1.03),row(7,3100+b,'B',1.13)]
def inspect(x):
    ref=c.analyse(x,A,A+7200)
    return grouped(x,A,A+7200,ref['paired'])
class Test(unittest.TestCase):
    def test_boundaries(self):
        for a in (0,30,30.001,-30):
            for b in (0,30,30.001,-30):
                k=inspect(times(a,b))
                self.assertEqual(k['paired']['primary']['won'],int(a<=30 and b<=30))
                self.assertEqual(k['paired']['secondary']['lost'],int(a<=30 and b<=30))
                self.assertEqual(k['other_risk_pass']['starts'],1)
                for g in c.WINDOWS:
                    z=k['paired'][g]
                    self.assertEqual(z['late_both'],int(a>30 and b>30))
                    self.assertEqual(z['late_end_only'],int(a<=30 and b>30))
    def test_terminal(self):
        x=times()
        x[4]['price']=x[5]['price']
        x[4]['at']+=56
        self.assertEqual(inspect(x)['paired']['primary']['tied'],1)
    def test_missing(self):
        x=times()
        self.assertEqual(inspect(x[:4])['paired']['primary']['missing'],1)
        self.assertEqual(inspect(x[:5])['paired']['primary']['missing'],1)
        self.assertEqual(inspect(x[:6])['paired']['secondary']['missing'],1)
        self.assertEqual(inspect([])['paired']['starts'],0)
    def test_no_overwrite(self):
        x=times();x[1]['yes']=set()
        x.extend([row(1,0,'C',approved=False),row(3,90,'C'),row(5,1150,'C',0.95)])
        k=inspect(x)
        self.assertEqual(k['paired']['starts'],1)
        self.assertEqual(k['other_risk_pass']['starts'],0)
        self.assertEqual(k['paired']['primary']['other_standard'],1)
    def test_integrity(self):
        x=times();p=c.analyse(x,A,A+7200)['paired']
        p['primary']['wins']=0
        self.assertRaises(ValueError,grouped,x,A,A+7200,p)
    def test_reversal(self):
        x=times(30,30)
        # The two pools share this price function. Only observed seconds differ.
        for v in x:v['price']={1150:1.05,1180:0.95}.get(v['time']-A,1)
        self.assertEqual(inspect(x)['paired']['primary']['won'],1)
        for v in x[2:]:v['pool']=('A',)if v['pool']==('B',)else('B',)
        self.assertEqual(inspect(x)['paired']['primary']['lost'],1)
    def test_new_duplication(self):
        bad=collections.Counter()
        original=o.convert([],bad.copy(),A,A+7200)
        q=row(1,-60,'A')
        self.assertRaises(ValueError,build,[q,q],bad,A,A+7200,original)
        flagged=o.convert([q,q],bad.copy(),A,A+7200)
        self.assertFalse(build([q,q],bad,A,A+7200,flagged)['clean'])
        self.assertTrue(build([],bad,A,A+7200,original)['clean'])
    def test_half(self):
        x=inspect(times());x['clean']=True
        for k in ('paired','other_risk_pass'):
            x[k]['starts']=6
            x[k]['primary'].update(complete=6,aligned=5,late_base_only=1,won=4,tied=1,strong_standard=4,strong_stress=4)
        self.assertTrue(half([x]*5)['paired']['passed'])
        x['clean']=False
        self.assertFalse(half([x]*5)['paired']['passed'])
        self.assertRaises(ValueError,half,[x]*4)
if __name__=='__main__':unittest.main()
