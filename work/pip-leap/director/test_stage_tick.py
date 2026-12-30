"""Simulate complete prefixes in memory. No recorded data paths."""
import gzip,unittest,json
from test_study_tick import basic
from stage_tick import FIRST,WARM,LAST,expected,decode,stage
LOCK='0'*64
def encode(kind,idx,**changes):
    t=expected(kind,idx)
    source=dict(kind=kind,n=idx,t=t,lock=LOCK,status='ready',began=t+.5,received=t+2)
    if kind=='local':
        source['data']=dict(at=t,rows=[['ETHUSDT','majors',t-1,99.9,99.8,100.1]])
    else:
        source['sent']=t+1
        source['data']=basic()[int(kind=='info')]['data']
        if kind=='tick':
            for x in source['data']['rows']:x['closeTime']=(t+1)*1000
    source.update(changes)
    return gzip.compress(json.dumps(source).encode('utf8'),mtime=0)
class ReceiptTest(unittest.TestCase):
    def test_first_six(self):
        a=stage(6,LOCK,encode)
        self.assertEqual(a['receipts'],{'tick ready':6,'info ready':2,'local ready':142})
        totals=a['report']['cohorts']['flags']['full']
        self.assertEqual((totals['total'],totals['resolved'],totals['changed']),(6,6,0))
        self.assertEqual(a['report']['marks']['flags']['stable']['reported'],6)
        self.assertEqual(max(x for x in a['inputs']if x.startswith('local')),'local-141')
    def test_full(self):
        a=stage(36,LOCK,encode)
        self.assertEqual(a['receipts'],{'tick ready':36,'info ready':12,'local ready':742})
        self.assertEqual(a['report']['cohorts']['flags']['full']['resolved'],36)
        self.assertEqual(expected('local',741),LAST)
    def test_partial(self):
        def fetch(k,i):
            if k=='tick'and i==1:return None
            return encode(k,i)
        a=stage(3,LOCK,fetch)
        self.assertEqual(a['report']['cohorts']['flags']['full']['resolved'],2)
        self.assertIsNone(a['report']['cohorts']['flags']['full']['by_slot'][1]['fraction'])
    def test_bad_envelope(self):
        for k,v in [('n',2),('t',1),('lock','x'*64),('received',FIRST+25.001),
                    ('sent',FIRST+13),('status','missed')]:
            with self.assertRaises(ValueError):
                decode(encode('tick',0,**{k:v}),'tick',0,LOCK)
    def test_boundary(self):
        x=decode(encode('tick',0,received=FIRST+25,sent=FIRST+12),'tick',0,LOCK)
        self.assertEqual(x['status'],'ready')
    def test_duplicate_local(self):
        r=['ETHUSDT','majors',WARM-1,99,98,100]
        with self.assertRaises(ValueError):decode(encode('local',0,data=dict(at=WARM,rows=[r,r])),'local',0,LOCK)
if __name__=='__main__':unittest.main()
