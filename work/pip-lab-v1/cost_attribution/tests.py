"""Offline unit, rounding and timing checks. No external or price file inputs."""
import copy,runpy,unittest
from fractions import Fraction
from pathlib import Path
m=runpy.run_path(str(Path(__file__).with_name('costs.py')))
def trade(q=150,base=100,deposit=True,bp=50):
    rate=Fraction(10000-bp,10000)
    raw=int(620000*Fraction(q,base)*rate*rate)*100000
    locked=4624177275 if deposit else 0
    charge=62000000000+306450000+locked
    return dict(reason='time',entry_price=base,exit_price=q,symbol='RAYUSDT',deposit=locked,debit=charge,
        gross=raw,net=raw-charge-306450000,decision=m['START'],entry=m['START']+3600,exit=m['START']+49*3600,duration=48)
def log():
    t=trade()
    return dict(status='resolved',trades=[t],funding_gates={'missing_fill':0},principal=62000000000,
        fees=612900000,deposits=4624177275,bought=1,sold=1,wins=1,stops=0,sales=t['gross'],net=t['net'],
        cash=800000000000+t['net'],closing=800000000000+t['net'])
class Cases(unittest.TestCase):
    def test_rational(self):
        for x in (3,53,1234567,12345678901234):
            for y in (1,121,98987,x-1,x,x+17):
                for r in (50,150):
                    for paid in (True,False):
                        q=trade(y,x,not paid,r)
                        a=m['sale'](q,{'RAYUSDT'} if paid else set(),r)
                        self.assertEqual(a['price'],int(Fraction(620000*y,x))*100000-62000000000)
                        self.assertEqual(a['net'],q['net'])
                        self.assertEqual(a['conversion'],a['price']+62000000000-a['receipts'])
    def test_rounded(self):
        q=trade(1,3)
        a=m['sale'](q,set(),50)
        b=m['aggregate']([a]*3)
        self.assertEqual(b['price'],(-1240002)*100000)
        self.assertEqual(b['net'],q['net']*3)
    def test_categories(self):
        for y,outcome in [(100,(0,0,0)),(101,(1,0,1)),(130,(1,1,0))]:
            a=m['sale'](trade(y),set(),50)
            self.assertEqual((a['positive_price'],a['positive_net'],a['lost_edge']),outcome)
    def test_empty(self):
        self.assertEqual(sum(m['aggregate']([]).values()),0)
        q=m['account']('first','standard',log())
        self.assertEqual(q['all']['net'],log()['net'])
        self.assertEqual(q['stop']['sold'],0)
    def test_bad_sale(self):
        for k,v in [('entry_price',0),('gross',False),('net',0),('symbol','X'),('debit',-1),('deposit',0),('reason','other'),('exit_price',None)]:
            q=trade()
            q[k]=v
            self.assertRaises(ValueError,m['sale'],q,set(),50)
        self.assertRaises(ValueError,m['sale'],trade(),{'RAYUSDT'},50)
    def test_wrong_input(self):
        for k,v in [('bought',2),('status','unresolved'),('cash',None),('closing',0),('sales',0),('fees',-1),('stops',1)]:
            a=log()
            a[k]=v
            self.assertRaises(ValueError,m['account'],'first','standard',a)
        for k,v in [('entry',m['START']),('exit',m['MID']),('duration',47),('decision',m['START']-1)]:
            a=log()
            a['trades'][0][k]=v
            self.assertRaises(ValueError,m['account'],'first','standard',a)
        a=log()
        a['trades'].extend(copy.deepcopy(a['trades']))
        self.assertRaises(ValueError,m['account'],'first','standard',a)
if __name__=='__main__':unittest.main()
