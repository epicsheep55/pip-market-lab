import unittest
import review as r
from test_review import get
from causes import diagnose,assess
def p(n):return dict(get(n)['cur'],depth=4000,top=20,largest=3,mint_disabled=True,freeze_disabled=True,safe=True)
A,B,C='DEV_WATCHER','TG_SCANNER','X_SENTIMENT'
class Cases(unittest.TestCase):
    def setUp(self):
        self.pts=[p(k)for k in(3000,3300,3600)]
    def test_timing(self):
        for k in (A,B,C):self.assertEqual(diagnose(k,self.pts[:2]),('fewer_than_three',False))
        self.assertEqual(diagnose(C,[p(3001),p(3300),p(3600)]),('too_short',False))
        self.assertEqual(diagnose(C,[p(3000),p(3320),p(3600)]),('no_pair',False))
    def test_value(self):
        self.pts[0]['depth']=None
        self.assertEqual(diagnose(B,self.pts[:2]),('fewer_than_three',True))
        self.assertEqual(diagnose(B,self.pts),('invalid',True))
        self.assertEqual(diagnose(C,self.pts),('unexplained',False))
    def test_duplicate(self):
        self.pts.insert(0,dict(self.pts[0],depth=14))
        self.assertEqual(diagnose(B,self.pts),('conflict',False))
        self.assertEqual(diagnose(C,self.pts),('conflict',False))
    def test_holder(self):
        self.pts[-1]['safe']=False
        self.assertEqual(diagnose(A,self.pts),('invalid',True))
        self.pts[-1]['audit_at']=None
        self.assertEqual(diagnose(A,self.pts),('no_current',False))
    def test_bound(self):
        q=get();out=assess([q],3500,4000)['all']['counts']
        self.assertEqual((out['additional_narrow'],out['additional_optimistic']),(0,1))
        q['cur']=p(3600)
        q['digest']=r.sha(r.enc(dict(version=r.VERSION,history=dict(current=q['cur'],previous=[],flagged=False,verified=True))))
        self.assertEqual(assess([q],3500,4000)['all']['counts']['additional_narrow'],1)
        q['digest']='wrong'
        self.assertEqual(assess([q],3500,4000)['all']['counts']['additional_narrow'],0)
    def test_empty(self):self.assertEqual(len(assess([],3500,4000)['seven']),0)
if __name__=='__main__':unittest.main()
