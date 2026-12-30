"""Compare independent monthly paths and isolate static-control clock conventions."""
from origins_ledger import HERE,H,RULES,CASES,Q,data,utc,us,FACTORS
from origins_mask import MACRO,NAMES,start,length
from hashlib import sha256
from collections import defaultdict,Counter
from datetime import datetime
from statistics import mean
import json,zipfile,io

EDGE=HERE.parent/'edge'/'origins'
CASES_EDGE=dict(zip(CASES,('primary','zero','adverse','joint')))
EPOCH=datetime(2020,1,1)
def index(t):
    h,r=divmod((utc(t)-EPOCH).total_seconds(),3600)
    assert not r
    return int(h)
def controls(records,m):
    prices={}
    for a in NAMES:
        stem=f'{a}USDT-1h-{m}'
        roots=[H/'quarantine',H/'archive']+([MACRO] if a=='BTC' else [])
        path=next(r/(stem+'.zip') for r in roots if (r/(stem+'.zip')).is_file())
        x=path.read_bytes()
        sig=path.with_suffix('.zip.CHECKSUM').read_text(encoding='ascii').split()
        assert sig==[sha256(x).hexdigest(),path.name] and sig[0]==records[a+'USDT',m]['sha256']
        with zipfile.ZipFile(io.BytesIO(x)) as f:
            assert f.namelist()==[stem+'.csv']
            lines=f.read(stem+'.csv').decode('ascii').splitlines()
            assert len(lines)==length(m)
        h0,h1,end=lines[0].split(','),lines[1].split(','),lines[-1].split(',')
        assert int(h0[0])==start(m)*3600000
        assert int(h1[0])==(start(m)+1)*3600000
        assert int(end[6])==(start(m)+length(m))*3600000-1
        prices[a]=(Q(h0[1]),Q(h1[1]),Q(end[4]))
    result=[]
    for h in (0,1):
        ratios={a:p[2]/p[h] for a,p in prices.items()}
        def net(r,case):return int(820000*FACTORS[case]*r)-820000-(6129 if case=='sol_stress' else 0)
        assumed={k:(net(ratios['BTC'],k),net(sum(ratios.values())/7,k)) for k in CASES}
        def parts(weights):
            return sum(int(p*FACTORS['primary']*ratios[a]) for p,a in zip(weights,NAMES))-sum(weights)
        # At 820,000 micro units, round-robin assignment of the six leftover
        # units leaves 117,142 to the last alphabetic name and 117,143 otherwise.
        assumed['apportioned']=parts([820000//7+int(j<820000%7) for j in range(7)])
        result.append(assumed)
    return result

def main():
    edge=json.loads((EDGE/'verified-monthly.json').read_text(encoding='utf-8-sig'))
    records={(r['symbol'],r['month']):r for r in json.loads((H/'manifest.json').read_text(encoding='utf-8-sig'))}
    covered=json.loads((HERE/'origins-mask.json').read_text(encoding='utf-8'))['available_months']
    endpoints={m:controls(records,m) for m in covered}
    rows=data(H/'Monthly.csv')
    legs=defaultdict(list)
    for s in data(H/'Monthly-sales.csv'):
        legs[s['strategy'],s['case'],s['period']].append(s)
    mismatches=Counter()
    examples={}
    reasons=Counter()
    comparing=0
    def check(field,want,have):
        if want!=have:
            mismatches[field]+=1
            examples.setdefault(field,(m,rule,case,want,have))
    for row in rows:
        m,rule,case=row['period'],row['strategy'],row['case']
        alt=edge[rule][CASES_EDGE[case]][m]
        check('architecture_BTC_00',endpoints[m][0]['primary'][0],us(row['btc']))
        check('architecture_static_00_apportioned',endpoints[m][0]['apportioned'],us(row['seven']))
        check('edge_static_01',endpoints[m][1][case],(alt['passive_BTC'],alt['passive_basket']))
        check('monthly_net',us(row['net']),alt['net'])
        check('drawdown',us(row['dd']),alt['drawdown'])
        for k,j in [('sales','exits'),('win_sales','wins'),('forced','forced'),('exposure_hours','hours'),('low_stops','stops')]:
            check('monthly_'+k,int(row[k]),alt[j])
        sales=legs[rule,case,m]
        assert len(sales)==len(alt['ledger'])
        for x,y in zip(sales,alt['ledger']):
            comparing+=1
            check('asset',x['asset'],y['symbol'])
            check('signal',index(x['signal_close_utc'])-1,y['signal_bar'])
            check('entry',index(x['entry_utc']),y['entry'])
            check('sale',index(x['exit_utc']),y['end'])
            check('buy_price',int(Q(x['entry'])*10**8),y['buy'])
            check('sale_price',int(Q(x['exit'])*10**8),y['sale'])
            for k,j in [('spent_micro','principal'),('net_micro','net'),('end_micro','wallet'),
                        ('basket_micro','matched_low'),('basket_close_micro','matched_close')]:
                check(k,int(x[k]),y[j])
            reason={'end':'forced','stop':'low'}.get(y['reason'],y['reason'])
            reasons[x['reason']+' | '+reason]+=1
            check('sale_reason',x['reason'],reason)
    static={}
    for h in (0,1):
        static[str(h)]={s:mean(z[h]['primary'][k] for z in endpoints.values())/1e6 for k,s in enumerate(('BTC','basket'))}
        static[str(h)]['basket_apportioned']=mean(z[h]['apportioned'] for z in endpoints.values())/1e6
    report=dict(comparisons=len(rows),sale_comparisons=comparing,static_values=static,reason_map=dict(reasons),
                differences=dict(mismatches),examples=examples)
    print(report)
    (HERE/'origins-crosscheck.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':main()
