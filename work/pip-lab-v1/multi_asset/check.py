"""Offline agreement of operator and independently prepared portfolios."""
import sys,csv,json,math,hashlib
from pathlib import Path
from decimal import Decimal as D
from collections import Counter
ROOT=Path(__file__).resolve().parent
FIRST=ROOT/'results'
SECOND=ROOT.parent/'teams'/'allocation_verifier'
PIN='aa5902b04f481692fed36fed29f1634655ba014902cc0dcde081d7e490d3723e'
OTHER='2086d95ed2c19bbad63b99c462d5f1bf5f38d74b2957e4a1b5550661374e621b'
def sha(p):
    assert p.resolve()==p
    return hashlib.sha256(p.read_bytes()).hexdigest()
def rows(p):
    with p.open(newline='',encoding='utf-8-sig') as file:return list(csv.DictReader(file))
def one(p,cols):
    source=rows(p);data={tuple(r[k]for k in cols):r for r in source}
    assert len(data)==len(source)
    return data
def cross():
    assert sha(FIRST/'Evidence.json')==PIN and sha(SECOND/'Evidence.json')==OTHER
    assert all(sha(FIRST/n)==h for n,h in json.loads((FIRST/'Evidence.json').read_bytes())['digests'].items())
    keys={'Targets':('strategy','month','symbol'),'Accounts':('strategy','cost','mode'),
          'Starts':('strategy','cost','mode','start'),'Months':('strategy','cost','mode','month')}
    files={};counts={};errors=Counter();samples=[]
    exact=set('months buys sales closures loss_months goal_months full_payouts'.split())
    numbers=set('cash paid net turnover fees drawdown opening closing daily_min daily_max weight'.split())
    maxima=Counter()
    for name,cols in keys.items():
        p=FIRST/(name+'.csv');q=SECOND/'scored'/p.name
        first,second=one(p,cols),one(q,cols)
        files[name]=dict(primary=sha(p),independent=sha(q))
        assert first.keys()==second.keys(),list(first.keys()^second.keys())[:6]
        for key,a in first.items():
            b=second[key]
            assert set(a)==set(b)
            for k,y in a.items():
                x=b[k]
                if k in numbers|exact:
                    v,u=D(y),D(x)
                    assert v.is_finite()and u.is_finite()
                    diff=abs(v-u)
                    ok=diff<=(D('0')if k in exact else D('1e-12')if k in {'weight','drawdown'}else D('0.000001'))
                    maxima[k]=max(maxima[k],diff)
                else:ok=x==y
                if not ok:
                    errors[k]+=1
                    if len(samples)<10:samples.append([name,key,k,x,y])
        counts[name]=dict(records=len(first),fields=sum(len(z)for z in first.values()))
    a=rows(FIRST/'Ceiling.csv');b=rows(SECOND/'scored'/'Hindsight.csv')
    assert len(a)==len(b)==115
    for x,y in zip(a,b):
        assert (x['start'],x['end'],x['threshold'])==(y['start'],y['end'],y['meets'])
        assert abs(float(x['amount'])-float(y['max_cash']))<.000001
    c=json.loads((FIRST/'Assets.json').read_bytes())
    for row in rows(SECOND/'scored'/'Assets.csv'):
        ob=c[row['symbol']]
        assert ob['start']==row['from_day']and ob['end']==row['through_day']and ob['trough']==row['trough_day']
        assert abs(ob['total_return']+1-float(row['ratio']))<1e-9
        assert abs(ob['peak_drop']-float(row['drawdown']))<1e-10
    return dict(evidence=PIN,review=OTHER,counts=counts,files=files,field_count=sum(z['fields']for z in counts.values()),
                unequal=dict(errors),examples=samples,maxima={k:str(v)for k,v in maxima.items()},bounds=len(a),check=sha(Path(__file__).resolve()))
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode
    obj=cross()
    print(obj['field_count'],obj['unequal'],obj['examples'][:3])
    if obj['unequal']:raise SystemExit(1)
    body=(json.dumps(obj,sort_keys=True,indent=1)+'\n').encode('utf-8')
    out=ROOT/'Checked.json'
    if not out.exists():
        with out.open('xb')as buf:buf.write(body)
    assert out.read_bytes()==body
    print(sha(out))
