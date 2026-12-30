"""No real data."""
from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check as c
def sample(current=False,flag=True,at=4200,cycle=4):
    p=dict(at=at)
    d=c.r.sha(c.r.enc(dict(version=c.r.VERSION,history=dict(current=p,previous=[],flagged=flag,verified=True))))
    row=dict(at=at+1,cycle=cycle,pool=('a','y'),cur=p,flagged=flag,family='issuer'if flag else 'stable',digest=d,market=True,observed=dict(at=at+1),match='count'if current else 'none',code='sale'if current else 'absent',yes={'v'} )
    return row
class Test(unittest.TestCase):
    def test_age(self):
        v=sample()
        for m,k,t,yes in (('a',3,599,False),('a',3,600,True),('a',3,601,True),('a',3,4199,True),('a',3,4200,False),('a',3,4201,False),('a',4,4000,False),('a',5,4000,False),('b',3,4000,False)):
            self.assertEqual(c.bucket(v,True,[(m,k,t)]),'prior_seen' if yes else 'prior_unlocated')
    def test_conflict(self):
        for edits in (dict(flagged=False),dict(match='both',flagged=False),dict(family='stable'),dict(digest='wrong')):
            with self.assertRaises(ValueError):c.flagged({**sample(),**edits},[])
        with self.assertRaises(ValueError):c.flagged(sample(True,False),[])
        with self.assertRaises(ValueError):c.flagged(sample(),[dict(at=4199)])
    def test_cache(self):
        for a,b,msg,k in [(1,0,'','count'),(1,2,'PrioR Launches Flagged','both'),(None,None,'no HIGH RISK','text'),(False,None,'','invalid'),(-1,1,'','invalid'),(1.0,1,'','invalid'),(0,0,None,'invalid'),(None,0,'No problem','none')]:
            self.assertEqual(c.classify(a,b,msg)[0],k)
            self.assertEqual(c.independent(a,b,msg),k)
    def test_order(self):
        earlier={**sample(True,True,3800,2),'pool':('a','x')}
        result=c.report([sample(),earlier],4000,4300)['all']
        self.assertEqual(result['rows_by_source']['prior_seen'],1)
        self.assertEqual(result['warning_tokens'],1)
        self.assertEqual(result['current_counts']['absent'],1)
        self.assertEqual(c.report([sample(True),earlier],4000,4300)['all']['rows_by_source']['row_count'],1)
        self.assertEqual(c.report([sample(False,False)],4000,4300)['all']['rows_by_source']['clear'],1)
    def test_repeat(self):
        with self.assertRaises(ValueError):c.report([sample(),sample()],4000,4300)
    def test_family(self):
        for a in (None,0,1,2,3,-1,1.0,True,False,'0',[],{}):
            for b in (None,0,1,-1,False,True):
                for text in (*c.WORDS,None,False,'','OK'):
                    self.assertEqual(c.classify(a,b,text)[0],c.independent(a,b,text))
if __name__=='__main__':unittest.main()
