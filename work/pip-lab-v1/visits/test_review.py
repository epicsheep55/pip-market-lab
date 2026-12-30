import collections,itertools,unittest,copy
import review as r
def fake(t=3600,positive=None):
    if positive is None:positive=r.MINIMUM-{'DEV_WATCHER'}
    e={k:None for k in r.MAPPING.values()}
    e.update(price=1.0,observed_at=t-5,audit_at=t-5,mint='AA',symbol='XX',pair='AB',quote_mint='Q',dex_id='P',token_program='T',source='live')
    no=[k for k in r.VETOES if k not in positive]
    votes=[dict(agent=k,vote='YES' if k in positive else 'NO',confidence=61,reason=r.WAIT.get(k,'ok'))for k in r.NAMES]
    d=dict(source='live',mode='live',roster=r.VERSION,cycle=t,at=t+1,symbol='XX',price=1.0,mint='AA',votes=votes,approved=False,
           vetoes=no,event='skip',reference_only=False,faults=[],evidence=e,evidence_hash=r.sha(r.enc(e)),market_at=t,yes=len(positive))
    d['market_hash']=r.sha(r.enc(dict(version=r.VERSION,history=dict(current=r.point(d,t),previous=[],verified=True,flagged=False))))
    return d
def get(t=3600):return r.parse(fake(t))
def summarize(rows):return r.aggregate(rows,collections.Counter(),3500,4050)
class Test(unittest.TestCase):
    def test_upper(self):
        a=summarize([get()])['seven']
        self.assertEqual((a['waiting_all'],a['history_consistent'],a['timing_ceiling'],a['actual_pattern'],a['times_present']),(1,1,1,0,0))
    def test_veto(self):
        a=summarize([r.parse(fake(positive=set(r.NAMES)-{'RUG_GUARD'}))])['seven']
        self.assertEqual((a['timing_ceiling'],a['actual_pattern'],a['best_full']),(0,0,None))
    def test_no_changes(self):
        a=summarize([r.parse(fake(positive=set(r.NAMES)))])['seven']
        self.assertEqual((a['timing_ceiling'],a['new_ceiling'],a['actual_pattern'],a['stored_approvals']),(1,0,1,0))
    def test_faults(self):
        for key,value in [('cycle',True),('reference_only',True),('market_at',8000),('price',1.1),('yes',12),('vetoes',['RUG_GUARD']),('approved',True),('votes',[]),('faults',['failed']),('source','demo'),('mode','study'),('event','approval'),('evidence_hash','incorrect'),('market_hash','')]:
            with self.subTest(k=key),self.assertRaises(ValueError):r.parse(dict(fake(),**{key:value}))
    def test_votes(self):
        for key,value in [('agent','RUG_GUARD'),('confidence',True),('confidence',110),('reason',''),('vote','MAYBE')]:
            d=fake();d['votes'][0][key]=value
            with self.assertRaises(ValueError):r.parse(d)
    def test_void(self):
        d=get()
        a=summarize([d,d])
        self.assertEqual(a['all']['rows'],0)
        self.assertEqual(a['all']['timing_ceiling'],0)
        self.assertEqual(a['excluded']['duplicate'],2)
    def test_ends(self):
        a=summarize([get(3499),get(4049),get(3500)])
        self.assertEqual(a['all']['rows'],2)
    def test_mark(self):
        for gaps,wanted in [((300,300),True),((600,600),True),((299,600),False),((600,601),False),((250,250),False)]:
            a,b=gaps
            pts=[get(h)['cur']for h in (3600-a-b,3600-b,3600)]
            self.assertEqual(r.marks(pts,False)[1],wanted)
    def test_conflicting(self):
        pts=[get(h)['cur']for h in (3000,3300,3600)]
        self.assertEqual(r.marks([pts[0],dict(pts[0],price=2.0)]+pts[1:],False),(False,False))
        self.assertEqual(r.marks([pts[0],dict(pts[0],price=1)]+pts[1:],False),(False,False))
    def test_stale_audit(self):
        pts=[get(h)['cur']for h in (3000,3300,3600)]
        pts[0]['audit_at']=2850
        self.assertTrue(r.marks(pts,False)[1]);self.assertFalse(r.marks(pts,True)[0])
    def test_integrity(self):
        a=get();earlier=[get(t)['observed']for t in (3000,3300)]
        a['digest']=r.sha(r.enc(dict(version=r.VERSION,history=dict(current=a['cur'],previous=earlier,verified=True,flagged=False))))
        self.assertTrue(r.observe(a,earlier)['times_present'])
        earlier[0]['price']=1.001
        self.assertFalse(r.observe(a,earlier)['history_consistent'])
    def test_two_rises_only(self):
        pts=[get(h)['cur']for h in (2950,3300,3350,3600)]
        self.assertTrue(r.marks(pts,False)[1])
    def test_unique_keys(self):
        with self.assertRaises(ValueError):r.decode(b'{"a":0,"a":1}')
    def test_all_votes(self):
        n=0
        for chosen in itertools.combinations(r.NAMES,10):
            n+=r.observe(r.parse(fake(positive=set(chosen))),[])['actual_pattern']
        self.assertEqual(n,6)
if __name__=='__main__':unittest.main()
