"""PIP-297. Fiscal period-end SEC fund holdings and dividend sensitivities."""
from pathlib import Path
from collections import defaultdict
import json
import sys
import hashlib
import importlib.util

BASE = Path(__file__).resolve().parent
PINS = {
    'compare.py':'97c66d87fb8d17a57c893582b1b32d186e6d1493f3c36ce09781a6cb71202a87',
    'Challenge.md':'11a3b8167aa78b230635e97253c19670da84486e3a59df6de4e872f3698cbdb1',
    'Bridge.md':'1fd7c6b8d9491c49338a7796846d8974de218c76ebf8cfa22c422b49359eb9dc',
    'Cash.csv':'729e3c568fb4e2474103708fabe6dd50f2f66b830ef0f5a35095f121b6d82526',
    'Holdings.csv':'cf534096505e5869770540d8a2da4e83ad50644d11a5e54ca2b1232637d2ec2b',
    'Sixth.csv':'88aca7bbe756fe83680525124e07c822be200e39b25b94b5ad413bf136eb35ab',
    'Rank.csv':'46dedb846fd4aef34c5d3153eaf2fa516eaf9bf3c86c5223eb5fcca095f65065',
    'Differences.csv':'56110db1db17a4a97226fb277a8132a6b29161908cd2687a99f9e14eb8abe964',
}


def module(script):
    spec=importlib.util.spec_from_file_location('reader',script)
    mod=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main():
    for file,h in PINS.items():
        if hashlib.sha256((BASE/file).read_bytes()).hexdigest()!=h:
            raise ValueError('changed '+file)
    c=module(BASE/'compare.py')
    c.main()
    _,spans,_=module(c.STUDY/'study.py').history()
    data={d:p for month in spans for d,p in month}
    dates=list(data)
    records=c.read(BASE/'Differences.csv')
    annual={(r['ticker'],int(r['year'])):float(r['published_pct']) for r in records}
    sixth=[]
    for source,rank in zip(c.read(BASE/'Sixth.csv'),c.read(BASE/'Rank.csv'),strict=True):
        y=int(source['year'])
        c.check(y+1==int(rank['year']) and source['ticker']==rank['local_sixth'], 'sixth order')
        public=float(source['return_pct'])
        fifth=rank['checked'].split('+')[-1] if not rank['unverified_pick'] else ''
        gap=annual[fifth,y]-public if fifth else None
        sixth.append(dict(selection_year=y+1, fifth=fifth or 'unresolved', sixth=source['ticker'],
                          sixth_local_minus_published_pp=round(float(rank['sixth_pct'])-public,7),
                          published_gap_pp=round(gap,2) if fifth else '',
                          worst_rounding_gap_pp=round(gap-.01,2) if fifth else ''))
    marked={}
    for row in c.read(BASE/'Holdings.csv'):
        y=int(row['period_end'][:4])
        c.check(row['period_end'].endswith('-12-31'), 'not a year end')
        unit=int(row['reporting_unit_usd'])/int(row['shares'])
        marked[row['ticker'],y]=(unit*int(row['reported_value']),unit/2)
    dividends=defaultdict(list)
    for row in c.read(BASE/'Cash.csv'):
        d=row['ex_date']
        dividends[row['ticker'],int(d[:4])].append((d,float(row['cash_per_then_share_usd'])))
    c.check(len(marked)==17 and len(dividends)==5 and all(len(v)==4 for v in dividends.values()),'coverage')
    out=[]
    for row in records:
        if row['status']=='rounding' and row['extreme']=='False':
            continue
        s,y=row['ticker'],int(row['year'])
        start,end=row['begin'],row['end']
        v0,e0=marked[s,y-1]
        v1,e1=marked[s,y]
        split=7 if (s,y)==('NFLX',2015) else 1
        v0,e0=v0/split,e0/split
        flows=dividends.get((s,y),[])
        total=100*(data[end][s]/data[start][s]-1)
        result=dict(ticker=s,year=y,split=split,cash_usd=round(sum(a for d,a in flows),5),
                    local_total_pct=round(total,8))
        for mode,lag in [('price',None),('ex',0),('prior',1)]:
            amount=v0
            if lag is not None:
                for d,a in flows:
                    c.check(start<d<=end and d in data,'missing date')
                    t=dates[dates.index(d)-lag]
                    amount-=a*data[start][s]/data[t][s]
            c.check(amount>e0,'negative basis')
            low=100*((v1-e1)/(amount+e0)-1)
            high=100*((v1+e1)/(amount-e0)-1)
            pct=100*(v1/amount-1)
            result[mode+'_pct']=round(pct,8)
            result[mode+'_low_pct']=round(low,8)
            result[mode+'_high_pct']=round(high,8)
            result[mode+'_local_minus_estimate_pp']=round(total-pct,8)
            result[mode+'_inside']=low<=total<=high
        out.append(result)
    c.check(len(out)==9,'flags')
    receipt=dict(inputs=PINS,code_sha256=c.digest(BASE/'bridge.py'),
                 outputs={'PriceCheck.csv':c.table('PriceCheck.csv',out),
                          'SixthCheck.csv':c.table('SixthCheck.csv',sixth)},
                 intervals={k:sum(x[k+'_inside'] for x in out) for k in ('price','ex','prior')})
    c.save('Bridge.json',json.dumps(receipt,indent=2,sort_keys=True)+'\n')
    print(receipt['intervals'])


if __name__=='__main__':
    main()
