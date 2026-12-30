"""Fabricated public market records only."""
import unittest,sys,random,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check as h
sys.path.insert(0,str(h.LAB/'visits'))
from test_review import fake
def sample(t=5000,top=15.0,largest=1.0,**updates):
    d=dict(at=t,audit_at=t-1,top=top,largest=largest,mint_disabled=True,freeze_disabled=True,safe=True)
    d.update(updates)
    return d
def points(**kw):return [sample(),sample(5300),sample(5600,**kw)]
class Tests(unittest.TestCase):
    def compare(self,arr,label):
        self.assertEqual(h.calculate(arr)[0],label)
        self.assertEqual(h.alternative(arr),label)
    def test_precision(self):
        for top,largest,out in ((15.5,1.25,'stable'),(15.500001,1.25,'top'),(15.5,1.2501,'largest'),(15.51,1.26,'both'),(10,.03,'stable')):
            self.compare(points(top=top,largest=largest),out)
    def test_authority(self):
        self.compare(points(safe=False),'authority')
        self.compare(points(mint_disabled=None),'incomplete')
        self.compare(points(top=-1),'incomplete')
        self.compare(points(largest=True),'incomplete')
    def test_history(self):
        x=points()
        self.compare([x[0],dict(x[0],largest=1)]+x[1:],'wait')
        self.compare([x[0],x[0]]+x[1:],'stable')
        self.compare(points(audit_at=5598),'wait')
        self.compare(points(audit_at=None),'wait')
    def test_aggregate(self):
        r=fake()
        row=h.decorate(h.r.parse,r)
        rec=h.aggregate([row],3590,4510)
        self.assertEqual(rec['all']['unknown'],1)
        self.assertEqual(rec['ten']['unknown'],0)
        for v in r['votes']:
            if v['agent']==h.M:v['confidence']=0
        r1=h.decorate(h.r.parse,r);self.assertEqual(r1['family'],'wait')
        self.assertEqual(h.aggregate([r1],3590,4510)['seven']['wait'],1)
        self.assertEqual(h.aggregate([r1,r1],3590,4510)['seven']['wait'],0)
        self.assertEqual(h.aggregate([dict(r1,digest='0'*64)],3590,4510)['all']['unverified'],1)
    def test_words(self):
        for k,(c,s)in h.MESSAGES.items():
            self.assertEqual(h.classify(dict(confidence=c,vote='NO',reason=s)),k)
            self.assertEqual(h.classify(dict(confidence=c,vote='YES',reason=s)),'unknown')
        msg='3 checks. Top ten +0.50 points, largest +0.25. Maximum increases 0.50 and 0.25 points.'
        for sign in ('YES','NO'):
            self.assertEqual(h.classify(dict(confidence=85,vote=sign,reason=msg)),'change')
        self.assertEqual(h.calculate(points(top=15.50001,largest=1.25))[1],h.digest(msg.encode()))
    def test_many(self):
        rng=random.Random(104)
        for j in range(1024):
            a=points(top=rng.uniform(14,16),largest=rng.uniform(.5,2))
            if j%5==0:a[1][rng.choice(['top','freeze_disabled','safe','largest'])]=rng.choice([False,0,1,None,True])
            if j%11==0:a[0]['audit_at']-=rng.randint(0,230)
            if j%13==0:a.insert(0,dict(a[0],top=rng.choice([14,15,15.0])))
            self.assertEqual(h.calculate(a)[0],h.alternative(a))
if __name__=='__main__':unittest.main()
