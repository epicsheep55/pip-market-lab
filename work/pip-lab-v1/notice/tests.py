"""No recorded data. The synthetic marker is unrelated to any market or wallet."""
from pathlib import Path
import sys,unittest,math
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check as c

vote=dict(roster='strength-pool-v1',cycle=1,at=100.,votes=[{'test':'A'},{'test':'B'}],evidence_hash='0'*64,market_hash='1'*64)
base=dict(armed=False,pending=False,message=c.OLD,blocked_ballot=c.key(vote)[1],blocked_cycle=1,at=105.)
def both(rows,decision=vote,kind='first'):
    return c.classify_all([(kind,decision)],rows)
class Trial(unittest.TestCase):
    def test_baseline(self):
        self.assertEqual(both([])['all']['absent'],1)
        self.assertEqual(both([base])['all']['old'],1)
        self.assertEqual(both([dict(base,message=c.SOL)])['first']['sol'],1)
        self.assertEqual(both([base],kind='repeat')['repeat']['old'],1)
    def test_conflicts(self):
        for change in [{},{'at':3},{'at':1000},{'armed':True},{'message':None},{'pending':0}]:
            self.assertEqual(both([base,{**base,**change}])['all']['ambiguous'],1)
        with self.assertRaises(ValueError):c.classify_all([('first',vote),('repeat',dict(vote,at=101))],[base])
    def test_ballot(self):
        for d in [dict(vote,evidence_hash='e'*64),dict(vote,market_hash='f'*64),dict(vote,cycle=2),dict(vote,votes=vote['votes'][::-1])]:
            self.assertEqual(both([base],d)['all']['absent'],1)
        for d in [dict(base,blocked_cycle=True),dict(base,blocked_cycle=1.),dict(base,blocked_ballot=None),{},dict(base,blocked_cycle='1')]:
            self.assertEqual(both([d])['all']['absent'],1)
    def test_bad(self):
        for f in ('armed','pending'):
            for x in [0,1,True,None,'false','',[]]:
                self.assertEqual(both([{**base,f:x}])['all']['unresolved'],1)
        for x in [None,[],c.SOL+' ',c.OLD.lower(),'Other']:
            self.assertEqual(both([dict(base,message=x)])['all']['unresolved'],1)
    def test_time(self):
        for t in (100,160,math.nextafter(160,0),math.nextafter(100,200)):
            self.assertEqual(both([dict(base,at=t)])['all']['old'],1)
        for t in (math.nextafter(160,200),math.nextafter(100,0),float('inf'),float('-inf'),float('nan'),True,None):
            self.assertEqual(both([dict(base,at=t)])['all']['unresolved'],1)
    def test_aggregate(self):
        second=dict(vote,cycle=2)
        z=c.classify_all([('first',vote),('repeat',second)],[base,dict(base,blocked_cycle=2,message=c.SOL)])
        self.assertEqual(sum(z['first'].values()),1)
        self.assertEqual(z['all']['old'],1)
        self.assertEqual(z['all']['sol'],1)
        z['first']['old']=0
        with self.assertRaises(ValueError):c.validate(z)
    def test_design(self):
        self.assertEqual(len(c.method()['public_source']),4)
if __name__=='__main__':unittest.main()
