import field_set as c, unittest
from types import SimpleNamespace as S
T=c.core.BEGIN
REF=S(fresh=lambda x,t,d:-5<=t-x<=d,entry_signal=lambda token:[True],ENTRY_READY=True)
def data(i=0,age=0,miss=0,veto=False,priced=True):
    at=T+i
    q=S(audit_at=None if age is None else at-age,contract_safe=True,mint_disabled=True,freeze_disabled=False,
        top10_pct=10,largest_pct=10,lp_locked_pct=100,notes=[],mint='A',quote_full=priced,quote_at=at,exit_quote_at=at)
    for k in c.KEYS[:miss]:setattr(q,k,None)
    return S(at=at,coin=q,cycle=i,signals={'RUG_GUARD'} if veto else {'RUG_GUARD','MACRO_CHIEF'})
def test(rows,edit=None):
    ctx=S(ref=REF),lambda *a:None,None
    why={(r.cycle,r.coin.mint):dict(amount=.62,MACRO_CHIEF='')for r in rows}
    main=c.core.one(rows,why,ctx)
    if edit:main.update(edit)
    return c.measure(rows,why,ctx,1,main)
class Test(unittest.TestCase):
    def test_empty(self):self.assertEqual(test([])['bins'],[0]*4)
    def test_bad_percent(self):
        for x in (True,False,-1,101,None,'3',float('nan'),float('inf')):
            self.assertFalse(c.flag(3,x))
    def test_bad_boolean(self):
        for x in (0,1,1.,None,'1'):self.assertFalse(c.flag(1,x))
        self.assertTrue(c.flag(2,False))
    def test_clock(self):
        a=test([data(0,120),data(1,121),data(2,121,3),data(3,None),data(4,None,6)])
        self.assertEqual(a['table'],dict(fresh=[0,0,0,0,0,0,1],late=[0,0,0,1,0,0,1],absent=[1,0,0,0,0,0,1]))
        self.assertEqual(a['gaps'],[2,2,2,1,1,1])
        self.assertEqual(a['together'],1)
    def test_overlap(self):
        a=test([data(1,veto=True),data(2,priced=False),data(3,miss=1)])
        self.assertEqual(a['together'],0)
    def test_bucket(self):
        self.assertEqual(test([data(0),data(899),data(900),data(3599)])['bins'],[2,1,0,1])
    def test_bad_end(self):
        for i in [-1,3600]:
            with self.assertRaises(ValueError):test([data(i)])
    def test_mismatch(self):
        with self.assertRaises(ValueError):test([data(1)],dict(fields=0))
    def test_previous(self):self.assertEqual(c.terms()['start'],T)
if __name__=='__main__':unittest.main()
