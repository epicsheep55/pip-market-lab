"""Check the aggregate boundary with temporary invented inputs only."""
from pathlib import Path
import sys,json,tempfile,copy
from unittest.mock import patch
from contextlib import redirect_stdout
from io import StringIO
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import verify_batch as check
import test_run as fake
import run as op
sys.path.pop(0)
def run(n,miss):
    with tempfile.TemporaryDirectory(dir=here) as d:
        lab=Path(d);folder=lab/'strong_return';day=lab/'day'
        for p in (folder,day,lab/'teams/strong_return_review'):p.mkdir(parents=True)
        for name in ('Plan.md','Design.json','run.py','test_run.py'):
            (folder/name).write_bytes((here/name).read_bytes())
        (lab/'teams/strong_return_review/compare.py').write_bytes(op.FILE_REVIEW.read_bytes())
        parts=[];pins=[];ref=fake.ref
        rows=fake.trial([(0,'weak'),(2,'yes'),(302,'veto'),(602,'approval'),(2000,'yes')])
        v,g=fake.day.compute(5,rows,fake.Counter())
        proof=op.assess(rows,fake.day,ref,fake.check,fake.a,fake.b)
        for i in range(5,5+n):
            if i in miss:
                pins.append('missing/missing');parts.append('missing');continue
            a,b=fake.day.periods[i]
            p=dict(period=i,pin=check.DAY,visits=dict(v,start=a,end=b),counts=g)
            raw=op.encode(p);k0=op.sha(raw)
            (day/f'reviews-{i:02}.json').write_bytes(raw)
            q=op.encode(dict(period=i,pin=check.DESIGN,day=k0,data=proof))
            (folder/f'Period-{i}.json').write_bytes(q)
            k1=op.sha(q)
            pins.append(k1+'/'+k0);parts.append(k1)
        with patch.object(check,'LAB',lab),patch.object(check,'HERE',folder),patch.object(op,'HERE',folder),patch.object(fake.day,'DAY',day),patch.object(op.time,'time',return_value=1798520400),redirect_stdout(StringIO()):
            op.aggregate(check.DESIGN,parts,fake.day)
            path=folder/f'Summary-{n}.json'
            h=op.sha(path.read_bytes())
            data=json.loads(path.read_bytes())
            result=check.match(n,h,pins)
            assert result['missing']==miss
            if len(miss)==n:return 0
            corrupt=0
            for name in ('strong','added','original'):
                for field in data['data']['arithmetic_sums'][name]:
                    bad=copy.deepcopy(data);bad['data']['arithmetic_sums'][name][field]+=1
                    raw=op.encode(bad);path.write_bytes(raw)
                    try:check.match(n,op.sha(raw),pins)
                    except ValueError:corrupt+=1
                    else:raise AssertionError('unexpected match')
            return corrupt
if __name__=='__main__':
    z=[run(4,[]),run(4,[5,8]),run(8,[6]),run(8,[]),run(8,list(range(5,13)))]
    assert z==[45,45,45,45,0]
    print('Synthetic sets',len(z),'alterations rejected',sum(z))
