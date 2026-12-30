"""Offline-only synthetic example fixtures for the depth report and mutation guards."""
from pathlib import Path
from copy import deepcopy
import hashlib,json,tempfile,unittest
from interior import compare_paths,band,root
from reconcile import verify,LOCK
HERE=Path(__file__).resolve().parent
def pool(name,token=0,fee=2500,liquidity=10**13):
    left,right=name.split('-')
    tick=token
    a,b=band(tick,60)
    return dict(ok=True,lower=a,upper=b,tick=tick,spacing=60,fee=fee,
        usable0=1<<62,usable1=1<<62,sqrt=(root(tick)+root(tick+1))//2,liquidity=liquidity,
        t0=left,t1=right,d0=9 if left=='WSOL'else 6,d1=9 if right=='WSOL'else 6)
def to(p,obj):
    blob=(json.dumps(obj,sort_keys=True)+'\n').encode()
    p.write_bytes(blob)
    return hashlib.sha256(blob).hexdigest()
def fake(loc,flavor='some'):
    primary=loc/'formula-lock.json'
    primary.write_bytes((HERE/'formula-lock.json').read_bytes())
    baseline=json.loads(primary.read_bytes())['capture-lock.json']
    (loc/'normalized').mkdir();(loc/'scores').mkdir()
    tags={}
    for n in range(1,10):
        slate=[]
        for delta in ('a','b'):
            tag=str(n)+delta
            late=delta=='b'
            shift=0 if not late else n%3*90-80
            moment=1800000000+7200*n+1020*int(late)
            cells={'WSOL-USDC':pool('WSOL-USDC',-28500+shift,100)}
            for ix,t in enumerate(('JUP','RAY','PYTH')):
                for q in ('USDC','WSOL'):
                    k=t+'-'+q
                    cells[k]=pool(k,200*ix-320+shift+(28500 if q=='WSOL'else 0),fee=500*(ix+1))
            blank=flavor=='all missing' or (flavor=='some'and tag=='4b')

            if flavor=='some':
                if n==1 and late:cells['JUP-WSOL']['usable1']=1
                if n==4:cells['RAY-USDC']=dict(ok=False,why='fee mode')
                if n==5 and late:moment+=200
                if n==6 and not late:cells['WSOL-USDC']['liquidity']=100
                if n==7 and not late:cells['PYTH-WSOL']['usable1']=10
            if blank:cells={k:dict(ok=False,why='no bank')for k in cells}
            period=dict(slot=tag,clock=None if blank else moment,bank=None if blank else moment+9999,
                pools=cells,rent=754475 if tag=='1a'and flavor!='all missing' else None)
            tags[tag]=to(loc/'normalized'/(tag+'.json'),period)
            slate.append(period)
        rows=compare_paths(*slate,None if flavor=='all missing'else 754475)
        receipt={k:tags[k]for k in ('1a',str(n)+'a',str(n)+'b')}
        to(loc/'scores'/(str(n)+'.json'),dict(index=n,calc=LOCK,pin=baseline,receipts=receipt,**rows))
class VerifyExamples(unittest.TestCase):
    def test_counts(self):
        for case in ('some','all missing','whole'):
            with tempfile.TemporaryDirectory()as tmp:
                dest=Path(tmp).resolve()
                fake(dest,case)
                for n in (1,3,9):
                    data=verify(n,dest)
                    self.assertEqual(len(data['observations']),6*n)
                    cnt=data['coverage']
                    self.assertTrue(all(sum(r.values())==n*3 for r in cnt.values()))
                    self.assertEqual(cnt['entry']['neither']==3*n,case=='all missing')
                if case=='whole':
                    self.assertEqual(data['verification']['legs'],243)
                    self.assertEqual(cnt['timed']['both'],27)
                if case=='some':
                    self.assertGreater(cnt['timed']['neither'],0)
                    self.assertGreater(cnt['timed']['direct_only'],0)
                    self.assertGreater(cnt['entry']['via_only'],0)

    def test_faults(self):
        with tempfile.TemporaryDirectory()as tmp:
            dest=Path(tmp).resolve()
            fake(dest,'whole')
            verify(1,dest)
            j=dest/'scores'/'1.json'
            original=json.loads(j.read_bytes())
            edit=[
                ('terms','two','break_even'),('terms','standard','fee_micros'),
                ('readings',0,'buy','atoms'),('readings',1,'asset'),
                ('readings',2,'immediate','atoms'),('readings',3,'delayed','atoms'),
                ('readings',4,'delayed','legs',0,'gross'),('elapsed',),
                ('readings',5,'delayed','after_costs','standard'),
                ('readings',5,'delayed','legs',1,'net'),('receipts','1b')]
            for keys in edit:
                new=deepcopy(original)
                obj=new
                for key in keys[:-1]:obj=obj[key]
                item=obj[keys[-1]]
                obj[keys[-1]]=item+1 if type(item)is int else '3'
                to(j,new)
                with self.assertRaises(ValueError):verify(1,dest)
            to(j,original);verify(1,dest)
            p=dest/'normalized'/'1a.json'
            sample=json.loads(p.read_bytes())
            sample['bank']+=1
            to(p,sample)
            with self.assertRaises(ValueError):verify(1,dest)
if __name__=='__main__':unittest.main(verbosity=2)
