"""Join the independently tested continuous study without overwriting the annual cases."""
import sys,json,csv
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from values import LAB,HERE,CASH,fresh,source,check,ts,h,stats
CASES='23f3eff2e98cf251d33b416f3bc3cf58c68c1d6f025bb5c546ae9b4d29965570'
TAGS={'Summary.json':'fe67cd29a481cdf79d654cd1dd9d07a4d7ad2907fb3f2b010588c532e9ffe797',
'common_clock/Daily.csv':'e82eb773a3cb94b023b62c2f0a90e24a72766f5c5c5b0943ecf69ea84db64bdb',
'common_clock/Trades.csv':'a0cc8d103ebd58c563e4dc72e38ff2f059bf055cc6eee2ed8a4bd57ce548b1ca'}

def add():
    previous=json.loads(source(HERE/'Cases.json',CASES))
    src=LAB/'teams/replication20'
    sums,daily,ledger=[source(src/k,p)for k,p in TAGS.items()]
    totals=json.loads(sums)
    sale=list(csv.DictReader(ledger.decode().splitlines()))
    series=list(csv.DictReader(daily.decode().splitlines()))
    out={}
    for case,fee in [('standard',3100),('stress',6200)]:
        result=totals['cases'][case]['sma']
        rows=[['BTC',ts(t['entry_date']),ts(t['exit_date']),int(t['gross_sale'])-620000,int(t['net']),t['reason']]for t in sale if t['case']==case and t['rule']=='sma']
        a,b=[[t for t in series if t['case']==case and t['rule']==name]for name in ('sma','hold')]
        check(len(a)==len(b)==1065 and all(r['date']==t['date']for r,t in zip(a,b,strict=True)))
        chart=[[ts(p['date']),int(p['equity']),int(q['equity'])]for p,q in zip(a,b)]
        hi=CASH
        low=0.
        for t,v,_ in chart:
            hi=max(hi,v)
            low=min(low,100*(v/hi-1))
        check(chart[-1][2]==totals['cases'][case]['hold']['ending'])
        check(result['sales']==12 and result['below_reference_entries']==12)
        s=dict(count=result['sales'],wins=sum(r[4]>0 for r in rows),fees=result['expenses'],gross=result['net']+result['expenses'],
             flat=fee,last=result['ending'],trim=result['best_gain_removed_net'],hold=chart[-1][2],ys=chart,
             dd=low,stops=sum(r[5]in ('stop','gap')for r in rows))
        out[case]=stats(s,rows)
    previous['vibe']['whole']=out
    return previous
if __name__=='__main__':
    o=add()
    b=(json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
    fresh(HERE/'WithContinuation.json',b)
    print(h(b),len(b))
    for k,v in o['vibe']['whole'].items():print(k,{j:a for j,a in v.items() if j not in ('rows','ys')})
