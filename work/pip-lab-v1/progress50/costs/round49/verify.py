"""PIP-397. No strategy, routing or price replay. Checks archived quantities only."""
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from itertools import product
from math import floor
from pathlib import Path
from runpy import run_path
import csv
import json
import sys

HERE=Path(__file__).resolve().parent
P=HERE.parents[1]
PRIOR=P/'ideas/round47'
OWNERS={'impulse':'bind','reversal':'scopes','churn':'margin','efficiency':'costs',
        'range_room':'slack','separation':'cash','breadth':'instruments',
        'distance':'illustration','critic':'challenge'}
KEYS=tuple(product(('full','restart'),('kucoin','binance'),(0,200)))
SCOPES=('whole','sale','coin','month')
CAP=F(62,100)
MICRO=1_000_000


def digest(raw):
    return sha256(raw).hexdigest()


def encode(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def manifest():
    if (not __debug__ or len(sys.argv)!=1 or sys.version_info[:2]!=(3,12)
            or not sys.flags.no_site or not sys.flags.isolated or not sys.dont_write_bytecode):
        raise SystemExit('Use Python 3.12 -B -I -S without arguments')
    method=['Plan.md','verify.py','breadth/Note.md','distance/Note.md']
    method+=[k+'/'+v+'.py' for k,v in OWNERS.items()]
    files='''Release.json Accounts.csv Sales.csv Summary.csv Agreement.json Freeze.json
             Plan.md Review.md critic/Sales.csv'''.split()
    pins={f:digest((PRIOR/f).read_bytes()) for f in files}
    assert pins['Release.json']=='c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c'
    related=json.loads((PRIOR/'Release.json').read_bytes())['files']
    assert all(pins[k]==related[k] for k in files[1:])
    sources='''../teams/quantity_hold/Rules.json costs/round39/breadth/Note.md
        costs/round39/distance/Note.md costs/round43/Review.md costs/round43/Results.json
        execution/round43/Review.md steps/Eligibility.md'''.split()
    return encode(dict(study=pins,reports={k:digest((P/k).read_bytes()) for k in sources},
                       method={k:digest((HERE/k).read_bytes()) for k in method}))


def key(r):
    return r['window'],r['feed'],int(r['micro'])


def limits(row):
    """Per-side USD. The cost bound is strict for a gain, entry bounds inclusive."""
    if row['sales']==0:
        return dict(limiting='empty',joint_micro=None,joint_limit=None,limit_inclusive=None)
    fixed,cash=row['minimum'],row['cash_limit']
    if min(fixed,cash)<0:
        return dict(limiting='entry_short',joint_micro=None,joint_limit=None,limit_inclusive=None)
    if row['strict_micro'] is None:
        return dict(limiting='no_gain',joint_micro=None,joint_limit=None,limit_inclusive=None)
    gain=row['signed']
    binding=min(fixed,cash,gain)
    labels=[n for n,x in (('62c',fixed),('10pct',cash),('gain',gain)) if x==binding]
    max_micro=min(floor(fixed*MICRO),floor(cash*MICRO),row['strict_micro'])
    assert max_micro>=0
    assert F(max_micro,MICRO)<gain and F(max_micro,MICRO)<=min(fixed,cash)
    assert F(max_micro+1,MICRO)>=gain or F(max_micro+1,MICRO)>min(fixed,cash)
    return dict(limiting='+'.join(labels),joint_micro=max_micro,
                joint_limit=binding,limit_inclusive=binding<gain)


def check_grid(sales,x):
    """Direct check against the retained cash path. Do not change any records."""
    balance=F(8)
    for s in sales:
        debit,credit=F(s['debit']),F(s['credit'])
        if debit+x>min(CAP,balance/10):
            return False
        balance-=debit+x
        balance+=credit-x
    return balance>8


def case(mods,k,scope,label,sales):
    amounts=mods['efficiency']['amounts'](sales)
    n=len(sales)
    row=dict(window=k[0],feed=k[1],micro=k[2],scope=scope,omitted=label,sales=n,**amounts)
    row.update(mods['churn']['measure'](n,row['net']))
    row.update(mods['range_room']['measure'](sales))
    row.update(mods['separation']['bound'](sales))
    row.update(limits(row))
    row['debits']=sum((F(s['debit']) for s in sales),F(0))
    assert row['debits']==row['principal']*F(1001,1000)+n*F(k[2],MICRO)
    assert row['debits']+row['total_slack']==n*CAP
    if n:
        tight=next(s for s in sales if s['entry']==row['tightest'])
        row.update(tight_coin=tight['symbol'],tight_units=tight['units'],tight_debit=tight['debit'])
        assert CAP-F(tight['debit'])==row['minimum']
        assert row['signed']*2*n==row['net']
    else:
        row.update(tight_coin='',tight_units='',tight_debit='')
    limit=row['joint_micro']
    if limit is None:
        assert not check_grid(sales,F(0))
    else:
        assert check_grid(sales,F(limit,MICRO))
        assert not check_grid(sales,F(limit+1,MICRO))
        assert check_grid(sales,row['joint_limit'])==row['limit_inclusive']
    return row


def tests():
    def demo(n,e,cash,margin,micro):
        return limits(dict(sales=n,minimum=e,cash_limit=cash,signed=margin,strict_micro=micro))
    unit=F(1,MICRO)
    assert demo(0,None,None,None,None)['limiting']=='empty'
    assert demo(1,unit,2*unit,unit,0)['joint_micro']==0
    assert demo(2,unit,2*unit,2*unit,1)['joint_micro']==1
    assert demo(1,unit,unit/2,3*unit,2)['limiting']=='10pct'
    assert demo(1,unit,-unit,3*unit,2)['joint_micro'] is None
    assert demo(1,unit,unit,-unit,None)['joint_micro'] is None
    assert demo(1,unit,unit,unit,0)['limit_inclusive'] is False
    assert demo(1,unit,unit,unit*2,1)['limit_inclusive'] is True
    lots=[dict(debit='.619999',credit='.63'),dict(debit='.610000',credit='.62')]
    assert check_grid(lots,unit)
    assert not check_grid(lots,unit*2)
    assert not check_grid([dict(debit='.5',credit='.51')],F('.005'))
    assert check_grid([dict(debit='.5',credit='.51')],F('.005')-unit)
    return 12


def display(x,ratio):
    if x is None:
        return ''
    if type(x) is bool:
        return int(x)
    if type(x) is not F:
        return x
    with localcontext(prec=96):
        if ratio:
            return format(Decimal(round(x*10**15)).scaleb(-15),'f')
        value=Decimal(x.numerator)/x.denominator
        assert F(value)==x
        return format(value,'f')


def table(rows):
    stream=StringIO(newline='')
    writer=csv.DictWriter(stream,fieldnames=list(rows[0]),lineterminator='\n')
    writer.writeheader()
    for r in rows:
        assert tuple(r)==tuple(rows[0])
        writer.writerow({k:display(v,k in ('signed','allowance','cash_limit','joint_limit'))
                         for k,v in r.items()})
    return stream.getvalue().encode('ascii')


def build():
    freeze=manifest()
    assert freeze==(HERE/'Frozen.json').read_bytes()
    mods={k:run_path(str(HERE/k/(v+'.py'))) for k,v in OWNERS.items()}
    controls={k:m['tests']() for k,m in mods.items()}
    controls['lead']=tests()
    assert all(type(n) is int and n>0 for n in controls.values())
    print('Synthetic checks',sum(controls.values()),controls,flush=True)
    accounts,sales=mods['impulse']['load'](P)
    with (PRIOR/'Summary.csv').open(encoding='utf-8-sig',newline='') as handle:
        summary=list(csv.DictReader(handle,strict=True))
    refs={key(r):r for r in summary}
    main={key(r):r for r in accounts}
    grouped=defaultdict(list)
    for row in sales:
        grouped[key(row)].append(row)
    assert set(main)==set(grouped)==set(refs)==set(KEYS)
    assert len(accounts)==len(summary)==len(KEYS)
    rows=[]
    for k in KEYS:
        subsets=mods['reversal']['select'](main[k],grouped[k],refs[k])
        assert tuple(subsets)==SCOPES
        for name,(label,retained) in subsets.items():
            row=case(mods,k,name,label,retained)
            if name=='whole':
                assert row['gross']==F(main[k]['gross']) and row['expense']==F(main[k]['cost'])
                assert row['baseline_ok'] and row['minimum']>=0
            rows.append(row)
    independent=mods['critic']['check'](P,rows)
    assert independent==len(rows)==32
    instruments=mods['breadth']['check'](P,sales)
    example=mods['distance']['check'](P)
    raw=table(rows)
    groups={}
    for scope in SCOPES:
        group=[r for r in rows if r['scope']==scope]
        groups[scope]=dict(cases=len(group),sales=sum(r['sales'] for r in group),
            at_50=sum(r['at_50'] for r in group),below_one=sum(r['below_one'] for r in group),
            below_200=sum(r['below_200'] for r in group),constraints=dict(Counter(r['limiting'] for r in group)),
            above_cash=sum(r['net']>0 for r in group),
            can_add_one_micro=sum(r['joint_micro'] is not None and r['joint_micro']>=1 for r in group))
    assert groups['whole']['sales']==len(sales)==678
    result=dict(frozen=digest(freeze),cases_sha256=digest(raw),controls=controls,
                scopes=groups,independent=independent,instruments=instruments,
                separate_illustration=example,
                historical_only=True,new_prices=0,verified_fills=0,live_authority=False)
    assert manifest()==freeze
    return {'Cases.csv':raw,'Results.json':encode(result)}


if __name__=='__main__':
    for name,body in build().items():
        assert body==(HERE/name).read_bytes(),name
        print(name,digest(body))
