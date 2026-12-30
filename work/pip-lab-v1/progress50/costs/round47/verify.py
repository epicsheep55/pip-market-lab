"""PIP-390. Read-only reconstruction at immutable recorded quantities."""
import csv
from decimal import Decimal, localcontext
from fractions import Fraction as Q
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
P=HERE.parents[1]
OLD=HERE.parent/'round45'
MODULES={'impulse':'bind','reversal':'principal','breadth':'hurdle','churn':'pairs',
         'efficiency':'recovery','separation':'conversion','range_room':'edges',
         'distance':'distributions','critic':'challenge'}
CHANGES=('25','27','29','31','35','37','41','43')


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def manifest():
    if (not __debug__ or len(sys.argv)!=1 or sys.version_info[:2]!=(3,12)
            or not sys.flags.isolated or not sys.flags.no_site or not sys.dont_write_bytecode):
        raise SystemExit('Use Python 3.12 -B -I -S, no arguments')
    method=['Plan.md','verify.py','separation/Note.md']+[f'{k}/{v}.py' for k,v in MODULES.items()]
    old={'Results.json':'be1479d778766dfa39c439d5c443811d3af8f95704d6f3a78636d2a8d18ac78b',
         'Cases.csv':'e5a1409ec55cb0ea301b7fb9acdc6b8d74a46f7fa3300ee0cabf51002af162f0',
         'Frozen.json':'a3e3b416867b55b13e3ad8e3dbe2898aa17d0619dced8a1997401487cc175387'}
    assert all(digest((OLD/k).read_bytes())==v for k,v in old.items())
    prior=json.loads((OLD/'Frozen.json').read_bytes())['archived']
    sales=['source/Sales.csv']+[f'ideas/round{k}/{f}Sales.csv' for k in CHANGES for f in ('','critic/')]
    pins={f:digest((P/f).read_bytes()) for f in sales}
    assert len(pins)==17 and all(prior[k]==v for k,v in pins.items())
    return encode(dict(prior=old,ledgers=pins,method={k:digest((HERE/k).read_bytes()) for k in method}))


def calculator(mods):
    def measure(sales,principal,gross,net,fees,drag):
        if (type(sales) is not int or sales<0 or
            any(type(v) is not Q for v in (principal,gross,net,fees,drag)) or
            (sales==0)!=(principal==0)):
            raise ValueError('Invalid count, amount or basis')
        r=mods['breadth']['measure'](gross,net,fees,drag,principal)
        amt=r['needed']
        r.update(mods['efficiency']['measure'](sales,principal,amt))
        r.update(mods['separation']['convert'](sales,principal,amt))
        assert amt==max(Q(0),-net) and r['exceeds']==(gross<0)
        assert r['deficit']==max(Q(0),amt-r['expense'])
        assert 999*r['priced_amount']==1000*amt
        if sales:
            assert r['fee_pct']+r['drag_pct']==r['hurdle_pct']
            assert r['uplift_pct']==max(Q(0),r['hurdle_pct']-r['gross_pct'])
            assert net+sales*r['cents']/100==max(net,Q(0))==net+principal*r['uplift_pct']/100
        return r
    return measure


def display(x,ratio=False):
    if x is None:
        return ''
    if type(x) is bool:
        return int(x)
    if type(x) is not Q:
        return x
    if ratio:
        # Display only. Exact integer ties-to-even, no intermediate rounding.
        scaled=round(x*10**9)
        sign='-' if scaled<0 else ''
        a,b=divmod(abs(scaled),10**9)
        return f'{sign}{a}.{b:09d}'
    with localcontext(prec=96):
        written=Decimal(x.numerator)/x.denominator
        assert Q(written)==x
        return format(written,'f')


def csvbytes(rows):
    buf=StringIO(newline='')
    writer=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    for r in rows:
        assert list(r)==list(rows[0])
        writer.writerow({k:display(v,'pct' in k or 'cents' in k or k=='priced_amount')
                         for k,v in r.items()})
    return buf.getvalue().encode('ascii')


def controls(measure):
    z=Q(0)
    assert display(z)=='0' and display(None)==''
    assert display(Q(-1,3),True)=='-0.333333333'
    assert display(Q(1,2*10**9),True)=='0.000000000'
    assert display(Q(3,2*10**9),True)=='0.000000002'
    assert display(Q('0.012345678901234'))=='0.012345678901234'
    assert measure(0,z,z,z,z,z)['cents'] is None
    yes=measure(2,Q(1),Q('0.04'),Q('0.01'),Q('.01'),Q('.02'))
    assert yes['gap']==Q('-.01') and yes['uplift_pct']==0
    same=measure(1,Q('.5'),Q('.002'),z,Q('.001'),Q('.001'))
    assert same['gap']==same['needed']==0 and same['gross_pct']==same['hurdle_pct']
    return 8


def cases(mods,measure):
    old=mods['impulse']['load'](P)
    totals=mods['reversal']['totals'](P,old)
    assert len(old)==72 and len(totals)==144
    out=[]
    for r in old:
        for scope,prefix in (('whole',''),('dropped','net_drop_')):
            key=r['rule'],r['window'],r['feed'],int(r['micro']),scope
            base=totals[key]
            sales=int(r[prefix+'sales'])
            assert sales==base['sales']
            principal=Q(base['principal'])
            gross,net,fees,drag=(Q(r[prefix+f]) for f in ('gross','net','fees','drag'))
            assert principal==1000*Q(r[prefix+'buy_commission'])
            assert Q(r[prefix+'cash'])==8+net and Q(r[prefix+'gross_cash'])==8+gross
            result=measure(sales,principal,gross,net,fees,drag)
            assert result['needed']==Q(r[prefix+'required_saving'])
            out.append(dict(rule=r['rule'],window=r['window'],feed=r['feed'],micro=key[3],scope=scope,
                            leader=r['net_leader'],sales=sales,principal=principal,
                            gross=gross,net=net,fees=fees,drag=drag,**result))
    return out


def build():
    frozen=manifest()
    assert frozen==(HERE/'Frozen.json').read_bytes()
    mods={k:run_path(str(HERE/k/(v+'.py'))) for k,v in MODULES.items()}
    measure=calculator(mods)
    tests={k:v['tests']() for k,v in mods.items()}
    tests['lead']=controls(measure)
    tests['integrated']=mods['range_room']['challenge'](measure)
    assert all(type(n) is int and n>0 for n in tests.values())
    print('Synthetic controls',sum(tests.values()),tests,flush=True)
    rows=cases(mods,measure)
    counts=mods['churn']['check'](rows)
    independent=mods['critic']['check'](P,rows)
    assert independent==len(rows)==144
    summaries=mods['distance']['summarize'](rows)
    assert len(summaries)==8
    for g in summaries:
        sub=[r for r in rows if all(r[k]==g[k] for k in ('window','scope','micro'))]
        assert len(sub)==g['cases']==18
        assert g['exceeds']==sum(r['gross']<0 for r in sub)
        assert g['positive_gap']==sum(r['net']<0 for r in sub)
        assert g['defined']==sum(r['sales']>0 for r in sub)
    files={'Cases.csv':csvbytes(rows),'Summary.csv':csvbytes(summaries)}
    scopes={}
    for which in ('whole','dropped'):
        group=[r for r in rows if r['scope']==which]
        scopes[which]=dict(cases=len(group),sales=sum(r['sales'] for r in group),
                           undefined=sum(not r['sales'] for r in group),
                           negative_gross=sum(r['gross']<0 for r in group),
                           positive_gross_but_loss=sum(r['gross']>0>r['net'] for r in group),
                           flat_gross=sum(r['gross']==0 for r in group),
                           positive_net=sum(r['net']>0 for r in group),
                           flat_net=sum(r['net']==0 for r in group))
    files['Checks.json']=encode(dict(frozen=digest(frozen),tests=tests,
                              hashes={f:digest(v) for f,v in files.items()},
                              matched=counts,independent=independent,counts=scopes,
                              reused_histories=72,new_simulations=0,verified_sales=0,live_authority=False))
    assert manifest()==frozen
    return files


if __name__=='__main__':
    for name,raw in build().items():
        assert raw==(HERE/name).read_bytes(),name
        print(name,digest(raw))
