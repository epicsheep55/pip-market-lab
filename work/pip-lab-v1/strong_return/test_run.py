"""Synthetic decisions only. No source trace, wallet or network required."""
from pathlib import Path
from collections import Counter
import sys,random,unittest,copy
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import run as r
sys.path.pop(0)
day,ref=r.methods()
check=r.module("independent",r.FILE_REVIEW).compare
fake=r.module("sim",r.LAB/'visits/test_review.py').fake
reader=day.reader
a,b=day.periods[5]
def d(t,status='yes',pool='one',cycle=None,ts=None,wait=0):
    ok=status in ('yes','approval','pattern')
    return dict(at=a+t,observed=a+(ts if ts is not None else t),cycle=cycle if cycle is not None else int(t*2)+1,pool=(pool,),
            strong=ok,veto=status=='veto',pattern=status in ('pattern','approval'),approved=status=='approval',
            history=status=='approval',waits=wait)
def perform(data):
    saved=copy.deepcopy(data)
    out=r.count(data,a,b)
    r.validate(out)
    assert data==saved and r.encode(out)==r.encode(check(data,a,b))
    return out
def trial(points):
    previous=[];rows=[]
    names=set(reader.NAMES)
    for secs,status in points:
        t=a+secs
        yes={'yes':reader.MINIMUM-{'DEV_WATCHER'},'veto':names-{'MACRO_CHIEF'},'approval':names,'weak':set()}[status]
        v=fake(t,yes)
        if status=='approval':v.update(approved=True,event='approval')
        history=dict(current=reader.point(v,t),previous=[q for q in previous if reader.fresh(q['at'],t,3600)],verified=True,flagged=False)
        v['market_hash']=r.sha(reader.enc(dict(version=reader.VERSION,history=history)))
        parsed=day.gate.decorate(reader.parse,v)
        previous.append(parsed['observed']);rows.append(parsed)
    return rows
class Cases(unittest.TestCase):
    def test_empty(self):
        v=perform([])
        self.assertFalse(v['potential'])
        self.assertFalse(any(v['added'].values()))
    def test_veto(self):
        b=perform([d(0,wait=3),d(300),d(900,'veto')])['strong']
        self.assertEqual((b['wait'],b['wait3'],b['strict'],b['any'],b['approval'],b['veto']),(1,1,1,1,0,1))
    def test_overlap(self):
        v=perform([d(0,'weak'),d(600),d(1200),d(1500),d(1801,'approval')])
        self.assertEqual((v['shared'],v['displaced'],v['added']['starts'],v['strong']['approval'],v['original']['approval']),(0,1,1,0,1))
    def test_split(self):
        v=perform([d(0,'approval'),d(30,wait=3),d(330),d(630,'approval')])
        self.assertEqual((v['potential'],v['original']['starts'],v['added']['approval']),(2,0,1))
    def test_late_first(self):
        v=perform([d(0),d(300,'weak'),d(600,'weak'),d(1000,'approval')])['strong']
        self.assertEqual([v[x]for x in ['strict','any','pattern','approval','other_approval']],[1,1,0,0,1])
        v=perform([d(0),d(300,'weak'),d(595,'weak'),d(1000,'approval')])['strong']
        self.assertEqual([v[x]for x in ['strict','any','approval','any_approval','other_approval']],[0,1,0,1,1])
    def test_edges(self):
        v=perform([d(0),d(600),d(1200,'approval'),d(1200.5),d(5999),d(6000,pool='two')])
        self.assertEqual([v['strong'][k]for k in ('starts','strict','approval')],[3,1,1])
        for change in (1,0.25):
            q=perform([d(0),d(600),d(1200+change,'approval')])['original']
            self.assertFalse(q['approval']or q['any_approval'])
    def test_clock(self):
        v=perform([d(0),d(200,'weak',ts=299),d(300,'approval',ts=300,cycle=0),d(600,'approval',ts=901)])
        self.assertEqual([v['strong'][k]for k in ('first','strict','any_approval')],[0,0,1])
    def test_pools(self):
        v=perform([d(0),d(600,'weak','two'),d(1200,'approval'),d(450,'yes','two')])['strong']
        self.assertEqual((v['pools'],v['strict'],v['any_approval']),(2,0,1))
    def test_inconsistent(self):
        for rows in [[d(0),d(0)],[d(0,'approval',wait=1)],[d(7200)],[d(304,ts=float('nan'))]]:
            with self.assertRaises(ValueError):r.count(rows,a,b)
    def test_replay(self):
        rows=trial([(-10,'weak'),(0,'weak'),(300,'yes'),(600,'veto'),(900,'approval'),(1200,'yes')])
        v,g=day.compute(5,rows,Counter())
        y=r.assess(rows,day,ref,check,a,b)
        self.assertEqual(v['all']['rows'],5)
        self.assertEqual(y['reference']['checked'],v['all']['rows'])
        self.assertEqual(y['new']['added']['approval'],1)
        self.assertEqual(y['new']['displaced'],1)
        rows[-1]['digest']='0'*64
        q=r.assess(rows,day,ref,check,a,b)
        self.assertEqual(q['excluded_history_or_time'],1)
        self.assertEqual(q['new']['displaced'],0)
    def test_duplicate(self):
        x=trial([(0,'yes')])
        self.assertEqual(r.assess(x+x,day,ref,check,a,b)['new']['eligible'],0)
    def test_missing(self):
        data=r.assess(trial([(0,'yes')]),day,ref,check,a,b)
        x=r.summarize([(5,None),(6,data),(7,data),(8,None)])
        self.assertEqual(x['missing'],[5,8])
        self.assertEqual(x['arithmetic_sums']['shared'],2)
        self.assertIsNone(r.summarize([(5,None)])['arithmetic_sums'])
    def test_published_contract(self):
        from contextlib import redirect_stdout
        from io import StringIO
        import tempfile
        from unittest.mock import patch
        tied=trial([(0,'weak'),(1,'yes'),(301,'veto'),(601,'approval')])
        z=r.assess(tied,day,ref,check,a,b)
        self.assertEqual(z['excluded_history_or_time'],1)
        self.assertEqual(z['new']['added']['approval'],0)
        rows=trial([(0,'weak'),(2,'yes'),(302,'veto'),(602,'approval')])
        v,g=day.compute(5,rows,Counter())
        class Block:
            @staticmethod
            def parse(y):raise ValueError('unexpected real input')
            @staticmethod
            def source(first,last):
                self.assertEqual((first,last),(a,b))
                return copy.deepcopy(rows),Counter()
        with tempfile.TemporaryDirectory(dir=here)as d,patch.object(r,'HERE',Path(d)),patch.object(day,'DAY',Path(d)),patch.object(day.gate,'visits',return_value=Block()),patch.object(day,'guard',return_value=None),patch.object(r.time,'time',return_value=b+31),redirect_stdout(StringIO()):
            folder=Path(d)
            for n in ('Plan.md','run.py','test_run.py'):
                (folder/n).write_bytes((here/n).read_bytes())
            pin=r.write(folder/'Design.json',dict(utc=a-1,files=r.version()))
            receipt=dict(period=5,pin=r.DAY,visits=v,counts=g)
            source=r.write(folder/'reviews-05.json',receipt)
            with self.assertRaises(ValueError):r.take(5,pin,'a'*64,day,ref)
            altered=copy.deepcopy(rows)
            with patch.object(Block,'source',return_value=(altered[:-1],Counter())):
                with self.assertRaises(ValueError):r.take(5,pin,source,day,ref)
            target=folder/'Period-5.json'
            self.assertFalse(target.exists())
            r.take(5,pin,source,day,ref)
            data=r.file(target)
            self.assertEqual(r.exact(target,r.sha(data))['data']['new']['added']['approval'],1)
            self.assertFalse(any(k in data for k in (b'"AA"',b'"AB"',b'"WHALE_TRACKER"',b'"pool"',b'"cycle"',b'"at"')))
            with self.assertRaises(ValueError):r.take(5,pin,source,day,ref)
            self.assertEqual(r.file(target),data)
    def test_reject_lower_count(self):
        result=perform([d(0),d(1210)])
        result['shared']=1;result['displaced']=1
        result['strong']['starts']=1
        with self.assertRaises(ValueError):r.validate(result)
    def test_many(self):
        rng=random.Random(1228103)
        for j in range(512):
            rows=[]
            for cycle in range(1,1+rng.randrange(80)):
                t=rng.randrange(0,7200)
                status=rng.choice(['yes','weak','veto','pattern','approval'])
                rows.append(d(t,status,rng.randrange(1,6),cycle,t-rng.randrange(0,121),rng.randint(0,3)if status=='yes'else 0))
            rng.shuffle(rows);perform(rows)
if __name__=='__main__':unittest.main()
