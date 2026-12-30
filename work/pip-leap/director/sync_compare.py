"""Compare all independently produced synchrony records after the release."""
from sync_verify import START,HOME,size,change,terms,R,Event,portfolio
from collections import Counter
from hashlib import sha256
from datetime import date,timedelta
import csv,json

LOCK='a19b82a530317c1969cc37e47f507b594bdec4ba2fa0921f110d38c7480ed9d2'
SOURCE=HOME.parent/'architecture'/'synchrony'
COST=dict(primary='primary',fifty_bp='high',no_cost='zero',sol_stress='adverse')
RULE=dict(all='all',filtered='kept')
def csvs(name):
    with (SOURCE/(name+'.csv')).open(encoding='utf-8-sig')as fp:
        yield from csv.DictReader(fp)
from quiet_verify import verify,transfer
from decimal import Decimal
from io import BytesIO
from zipfile import ZipFile
DAY0={'mixed':date(2024,8,1),'ecosystem':date(2025,2,1),
      'same_mixed':date(2025,2,1),'same_ecosystem':date(2025,2,1)}
BANDS=('2–3','3–5','5–10','10+')
def endpoints(src,groups):
    # Explicitly read the six target series at 17–18, 23–00, 01–02 and 07–08 UTC.
    results={}
    for family,sources in src.items():
        for key,digest in sources.items():
            k=key.split('-')
            if k[0]=='SOLUSDT':continue
            asset=k[0][:-4]
            yr,mo=map(int,k[-2:])
            step=12 if k[1]=='5m' else 1
            folder=transfer.SIB if step==12 else verify.BTC if asset=='BTC' else verify.ARCH/'archive'
            buf,sig=transfer.read_blob(folder,key)
            assert sig==digest
            with ZipFile(BytesIO(buf))as arc:lines=arc.read(key+'.csv').splitlines()
            count,rem=divmod(len(lines),24*step)
            assert not rem
            for offset in range(count):
                day=date(yr,mo,1)+timedelta(days=offset)
                for h in (1,7,17,23):
                    start=(offset*24+h)*step
                    split=[x.split(b',') for x in lines[start:start+step]]
                    valid=[(i,p)for i,p in enumerate(split)if int(p[8])>0]
                    assert valid
                    pick=valid[-1]if h>7 else valid[0]
                    tick=int(Decimal(pick[1][4 if h>7 else 1].decode())*100000000)
                    results[asset,day,h]=tick,(pick[0]==(step-1 if h>7 else 0))
    return results
def standard(a):
    return dict(net=a['net'],first=a['first'],second=a['second'],end=a['end'],
                daily_max_drawdown=a['daily_dd'],sales=a['count'],wins=a['win'],low=a['low'],
                subminimum=a['under_42'],unfunded=a['blocked'],best=a['best'],without_best=a['without_best'],
                best_asset=a['best_asset'],without_top=a['without_best_asset'],distinct=len(a['contributions']),
                beyond_gas=a['extra_gas_trips'])
def compare():
    payload=(HOME/'sync-verification.json').read_bytes()
    assert sha256(payload).hexdigest()==LOCK
    info=json.loads(payload)
    groups=info['windows']
    summary=json.loads((SOURCE/'Summary.json').read_text(encoding='utf-8-sig'))
    report={}
    timing=Counter()
    gaps={}
    endpoints_by_day=endpoints(info['sources'],groups)
    events={k:{item['day']:Event(**item) for item in val['events']}for k,val in groups.items()}
    ledger={(name,cost,kind):{tx[0]:tx[1:] for tx in panel[kind]['sales']}
            for name,w in groups.items()for cost,panel in w['panels'].items()for kind in ('all','kept')}
    hits=Counter()
    trials=Counter()
    errs=Counter()
    examples={}
    def check(row,reference):
        for field,value in reference.items():
            trials[table]+=1
            x=row[field]
            if value is None:ok=x in ('',None)
            elif isinstance(value,bool):ok=str(x)==str(value)
            elif isinstance(value,R):ok=abs(float(x)-float(value))<2e-7
            elif isinstance(value,str):ok=x==value
            else:ok=int(x)==value
            if not ok:
                errs[f'{table}.{field}']+=1
                examples.setdefault(f'{table}.{field}',[index,str(value),x])
    def pricing(day,a,h,flag):
        p,active=endpoints_by_day[a,day,h]
        if not active:timing[flag]+=1
        return p
    for table in ('Choices','Accounts','Fixed','Bands','Daily','Transactions','Without','Summary'):
        records=summary['panel'] if table=='Summary' else csvs(table)
        seen=set()
        for index,row in enumerate(records):
            hits[table]+=1
            label=row['window']
            cut=groups[label]
            options=cut['names']
            if table=='Choices':
                n=int(row['day'])
                d=DAY0[label]+timedelta(days=n)
                past=d-timedelta(days=1)
                v={key:R(pricing(past,key,23,'signal_last'),pricing(past,key,17,'signal_first'))-1 for key in options}
                target=min(v,key=lambda a:(-v[a],a))
                growth=v[target]
                wide=sum(y>=R(1,100) for y in v.values())
                valid=growth>=R(2,100)
                k=sum(growth>=R(z,100) for z in (3,5,10))
                check(row,dict(date=d.isoformat(),winner=target,numerator=growth.numerator,
                               denominator=growth.denominator,count=wide,band=BANDS[k] if valid else 'below2',
                               signal=valid,keep=valid and wide<5))
                assert valid==(n in events[label])
                if valid:
                    rec=events[label][n]
                    assert rec.target==target and rec.breadth==wide
                    assert rec.buy==pricing(d,target,1,'entry')
                    if not rec.low:assert rec.sell==pricing(d,target,7,'timer')
                    if wide<5:
                        for h,code in [(1,'kept_entry'),(7,'kept_timer')]:
                            if not endpoints_by_day[target,d,h][1]:
                                timing[code]+=1
                                gaps.setdefault(label,[]).append([str(d),target,code])
                identifier=label,n
            else:
                case=COST[row['case']]
                s=cut['panels'][case]
                identifier=(label,case)
                if table in ('Accounts','Daily','Transactions'):
                    kind=RULE[row['rule']]
                    identifier+=(kind,)
                    history=ledger[identifier]
                if table=='Accounts':check(row,standard(s[kind]))
                elif table=='Daily':
                    n=(date.fromisoformat(row['day'])-DAY0[label]).days
                    previous=max((j for j in history if j<=n),default=-1)
                    close=START if previous<0 else history[previous][-1]
                    gain=history[n][1] if n in history else 0
                    check(row,dict(net=gain,wealth=close))
                    identifier+=(n,)
                elif table=='Without':
                    a=row['excluded']
                    independent=portfolio([x for x in events[label].values()if x.target!=a],cut['days'],case,True)
                    assert s['kept']['without'][a]==independent['net']
                    check(row,standard(independent))
                    identifier+=(a,)
                elif table=='Transactions':
                    n=int(row['day'])
                    ref=events[label][n]
                    money,profit,balance=history[n]
                    check(row,dict(start=ref.entry,end=ref.exit,asset=ref.target,past_pct=R(ref.gain_num*100,ref.gain_den),
                         count=ref.breadth,admitted=ref.breadth<5,reason='low' if ref.low else 'timer',
                         entry_ticks=ref.buy,exit_ticks=ref.sell,amount=money,fixed=terms(case)[2],
                         profit=profit,balance=balance))
                    identifier+=(n,)
                elif table=='Fixed':
                    n=int(row['day'])
                    ref=events[label][n]
                    p=size(START,case)
                    low,close=(sum(change(p//6+int(i<p%6),q[0],q[point],case)
                                 for i,q in enumerate(ref.refs))for point in (1,2))
                    check(row,dict(asset=ref.target,group=BANDS[ref.band],keep=ref.breadth<5,
                          profit=change(p,ref.buy,ref.sell,case),amount=p,six_low=low,six_close=close))
                    identifier+=(n,)
                elif table=='Bands':
                    j=BANDS.index(row['group'])
                    sub=s['fixed']['bands'][j]
                    check(row,dict(considered=sub['signals'],kept=sub['kept'],skipped=sub['signals']-sub['kept'],
                                   contribution=sub['selected'],conditional_mean_total=R(sub['expectation']),gap=R(sub['edge'])))
                    identifier+=(j,)
                elif table=='Summary':
                    fixed=s['fixed']
                    ref=fixed['unconditional']
                    whole=s['all']
                    check(row,dict(**standard(s['kept']),basket_close=fixed['basket_close'],basket_low=fixed['basket_low'],
                                   benefit=s['effect'],conditional_edge=R(fixed['adjusted_edge']),considered=cut['eligible'],
                                   constant=ref['selected'],constant_full=ref['total'],constant_missed=fixed['fixed_removed'],
                                   kept=ref['kept'],mixed_bands=sum(a['mixed']for a in fixed['bands']),
                                   rejected_dynamic=s['rejected'],same_count=R(ref['expectation']),sizing_effect=s['resizing'],
                                   skipped=cut['rejected'],stratified=R(fixed['adjusted_expectation']),
                                   unfiltered=whole['net'],unfiltered_sales=whole['count'],unfiltered_wins=whole['win'],
                                   worse_edge=fixed['weak_edge'],worst_omission=min(s['kept']['without'].values())))
            assert identifier not in seen
            seen.add(identifier)
    expected=dict(Choices=2490,Accounts=32,Fixed=3700,Bands=64,Daily=19920,Transactions=6188,Without=96,Summary=16)
    assert hits==expected
    report=dict(input_digest=LOCK,rows=dict(hits),checked_fields=dict(trials),timing=dict(timing),kept_gaps=gaps,
                mismatch_counts=dict(errs),examples=examples)
    print('rows',hits,'checked',sum(trials.values()),'errors',errs,'example',str(examples)[:550])
    print('Timing gaps',timing,{k:len(v) for k,v in gaps.items()})
    (HOME/'sync-comparison.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
if __name__=='__main__':compare()
