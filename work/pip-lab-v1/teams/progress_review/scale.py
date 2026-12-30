"""Independent PIP-204 monthly check. Only published aggregate reports are opened."""
import csv
import hashlib
import io
import json
import statistics
import sys
from decimal import Decimal as D, ROUND_HALF_UP
from fractions import Fraction as F
from pathlib import Path

assert sys.version_info[:2]==(3,12) and __debug__
HERE=Path(__file__).resolve().parent
UNIT=1_000_000
CAPITAL=40_000*UNIT
TICKET=3_100*UNIT
TOLLS={'standard':(20,3_100),'lower':(10,310),'higher':(50,6_200)}
SOURCES={}
digest=lambda data: hashlib.sha256(data).hexdigest()
def read(name):
    p=HERE.parent/name
    assert p.resolve().is_relative_to(HERE.parent)
    b=p.read_bytes()
    SOURCES[name]=digest(b)
    return json.loads(b) if name.endswith('.json') else list(csv.DictReader(io.StringIO(b.decode('utf-8-sig'))))

def month_key(offset):
    year,month=divmod(7+offset,12)
    return f'{2025+year}-{month+1:02d}'

def cents(x):
    f=F(x)
    return str((D(f.numerator)/(UNIT*f.denominator)).quantize(D('0.01'),rounding=ROUND_HALF_UP))

def stats(rows):
    amounts=[r['net'] for r in rows]
    n=len(rows)
    assert n in (4,12,16) and len(set(amounts))==n
    total=sum(amounts)
    high,low=max(amounts),min(amounts)
    mean=F(total,n)
    median=F(sum(sorted(amounts)[n//2-1:n//2+1]),2)
    assert mean==statistics.mean(list(map(F,amounts))) and median==statistics.median(list(map(F,amounts)))
    best=rows[amounts.index(high)]['month']
    worst=rows[amounts.index(low)]['month']
    assert high>0 and low<0 and total-high==sum(r['net'] for r in rows if r['month']!=best)
    counts=[sum(x>=threshold*UNIT for x in amounts) for threshold in (400,4_000)]
    assert all(x not in (400*UNIT,4000*UNIT) for x in amounts)
    assert 0<=counts[1]<=counts[0]<=n
    return dict(months=n,sales=sum(r['sales'] for r in rows),at_least_400=counts[0],at_least_4000=counts[1],
                losses=sum(x<0 for x in amounts),zero=sum(x==0 for x in amounts),
                mean_fraction=[mean.numerator,mean.denominator],median_fraction=[median.numerator,median.denominator],
                best_month=best,best=high,worst_month=worst,worst=low,total=total,without_best=total-high,
                usd_rounded={name:cents(x) for name,x in [('mean',mean),('median',median),('best',high),
                              ('worst',low),('total',total),('without_best',total-high)]})

def block(rows,window,rate,offset,months,sales):
    prior_cash=CAPITAL
    carry=closed=0
    out=[]
    cost=TICKET+TOLLS[rate][1]
    assert len(rows)==months
    for index,r in enumerate(rows):
        assert r['case']=='scaled' and r['rate']==rate and r['window']==window
        assert r['month']==month_key(offset+index)
        v={k:int(r[k]) for k in ['opening','cash_end','open_cost','credits','debits','end','net','n']}
        assert v['opening']==prior_cash+carry
        assert v['cash_end']==prior_cash+v['credits']-v['debits']
        assert v['end']==v['cash_end']+v['open_cost']
        assert v['end']-v['opening']==v['net']==v['credits']-v['debits']+v['open_cost']-carry
        assert v['open_cost'] in (0,cost)
        assert v['debits']==cost*(v['n']+int(v['open_cost']>0)-int(carry>0))
        if window!='extension':
            assert (r['above_fixed']=='True')==(v['net']>400*UNIT)
            assert (r['equals_fixed']=='True')==(v['net']==400*UNIT)
            assert int(r['purchases'])*cost==v['debits']
        prior_cash,carry=v['cash_end'],v['open_cost']
        closed+=v['n']
        out.append(dict(month=r['month'],net=v['net'],usd_rounded=cents(v['net']),sales=v['n']))
    assert closed==sales and carry==0 and prior_cash==CAPITAL+sum(r['net'] for r in out)
    return dict(window=window,start=CAPITAL,stake=TICKET,sales=sales,months=out)

def build():
    pub=read('scale_question/Publication.json')
    old=read('scale_question/Monthly.csv')
    assert pub['sha256']['Monthly.csv']==SOURCES['scale_question/Monthly.csv']=='83b6fc53ae535f9e477759c1bae7a6793c6596fe0cce33838e21c59b5d4e52c9'
    comparison=read('later_prices/Match.json')['checked']['Results.json']
    extra=read('later_prices/Results.json')
    assert comparison['identical'] and comparison['values']==990
    assert comparison['peer']==comparison['lead']==SOURCES['later_prices/Results.json']=='a51ad4e0bd77e2e4d11e3499d9983f06027eb005c34bb2eed3a3de15d67e11c2'
    cases={}
    for rate,(bps,fixed) in TOLLS.items():
        prior=[r for r in old if r['case']=='scaled' and r['rate']==rate]
        assert len(prior)==12
        windows=[block([r for r in prior if r['window']==w],w,rate,i,6,124) for i,w in
                 [(0,'validation'),(6,'later')]]
        ep=extra['scaled|'+rate]
        account=ep['account']
        assert account['principal']==TICKET and account['start']==CAPITAL and account['first_block'] is None
        assert ep['funded']==account['n']==len(ep['changes'])==83
        assert sum(ep['changes'])==ep['funded_change']==account['net']==account['budget_end']-CAPITAL
        windows.append(block(ep['monthly'],'extension',rate,12,4,83))
        months=[r for win in windows for r in win['months']]
        offset=0
        for r in months[12:]:
            stop=offset+r['sales']
            assert sum(ep['changes'][offset:stop])==r['net']
            offset=stop
        info={label:stats(sub) for label,sub in [('original_12',months[:12]),('later_4',months[12:]),('descriptive_16',months)]}
        assert info['later_4']['total']==account['net'] and info['later_4']['without_best']==account['no_month_net']
        assert info['later_4']['best']==account['best_month'] and info['later_4']['losses']==account['negative_months']
        for k in ['months','sales','losses','zero','at_least_400','at_least_4000','total']:
            assert info['descriptive_16'][k]==info['original_12'][k]+info['later_4'][k]
        cases[rate]=dict(bps_per_side=bps,fixed_per_side=fixed,blocks=windows,stats=info)
    for n in range(16):
        for idx,(start,end) in enumerate([(0,6),(6,12),(12,16)]):
            if start<=n<end:
                higher,standard,lower=[cases[rate]['blocks'][idx]['months'][n-start] for rate in ('higher','standard','lower')]
                assert higher['month']==standard['month']==lower['month']==month_key(n)
                assert higher['sales']==standard['sales']==lower['sales']
                assert higher['net']<standard['net']<lower['net']
    return dict(checker_sha256=digest(Path(__file__).read_bytes()),sources=SOURCES,
                scope='Monthly settled changes from three independently reset schedules, grouped 6 + 6 + 4. No annualization or running balance.',
                units='Money in microdollars except usd_rounded. Mean and median fractions are exact [numerator,denominator] in microdollars.',
                threshold_usd=[400,4000],test='>=',source_fields_matched=990,actual_months=16,
                rates=cases)

if __name__=='__main__':
    result=build()
    file=HERE/'Scale.json'
    content=(json.dumps(result,sort_keys=True,indent=2)+'\n').encode()
    if file.exists():
        assert file.read_bytes()==content,'Preserve the first receipt if inputs change.'
    else:
        file.write_bytes(content)
    print(digest(content))
    for rate,case in result['rates'].items():
        for name,row in case['stats'].items():
            print(rate,name,row['at_least_400'],row['at_least_4000'],row['losses'],row['usd_rounded'])
