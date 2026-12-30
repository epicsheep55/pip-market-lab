"""Apply the same frozen formulas to the fixed January 2020 cross-section. No downloaded code."""
import origins_reject as src,origins_data as d, archive as a, replay as r
from datetime import datetime,timezone
from statistics import mean, median
from pathlib import Path
import csv,io,json
DIR=d.HERE
CASES=('primary','no_cost','sol_stress','higher_with_stop')
def lock():
    keys={'locked.json':'b87327b6418d262f270ef62c045118fa9590bf7e656bdb5aee84c96f2c78ca43',
          'amendment.json':'9c3ca4fd99172f4e57d03207785a2c98fb7edbf0864b0106248417e704d8360f',
          'amendment-2.json':'3cc62a2253c39107ae0d4377518838ac883e391c89acbb18efe96db7d55082ab'}
    for k,v in keys.items():a.require(a.dig((DIR/k).read_bytes())==v,'archive scope')
    for name,sha in json.loads((DIR/'locked.json').read_bytes())['files'].items():
        a.require(a.dig((DIR.parent/name).read_bytes())==sha,'changed '+name)
    for key,p in (('amendment.json','origins_safe.py'),('amendment-2.json','origins_reject.py')):
        a.require(a.dig((DIR.parent/p).read_bytes())==json.loads((DIR/key).read_bytes())['additional'],'changed parser')
def period(begin,end,data,tag):
    warm=begin-224*3600
    required=set(range(warm,end,3600))
    q={s:sorted(required-set(data[s]))for s in d.SYMS}
    lost={t for v in q.values() for t in v}
    gap={'month':tag,'begin':r.utc(begin),'end_exclusive':r.utc(end),'covered':not bool(lost),'hours':(end-begin)//3600,
         'missing_warmup_hours':len([t for t in lost if t<begin]),'missing_test_hours':len([t for t in lost if t>=begin]),
         'asset_hours_missing':sum(map(len,q.values())),'by_asset':','.join(k+'='+str(len(v))for k,v in q.items()if v)}
    if lost:return gap,None
    return gap,r.Tape({s:{t:data[s][t]for t in required}for s in d.SYMS},warm,begin,end)
def nextmonth(month):
    y,m=map(int,month.split('-'))
    return a.ts(y,m),a.ts(y+(m==12),1 if m==12 else m+1)
def stats(t,label):
    details=[];ledger=[]
    for rule in r.RULES:
        ev=r.events(t,rule)
        for case in CASES:
            spec='fifty_bp'if case=='higher_with_stop'else case
            trend=r.events(t,rule,1,True)if case=='higher_with_stop'else ev
            marks,rows=r.values(t,rule,spec,trend)
            total=marks[-1]-r.OPENING
            a.require(total==sum(k['net_micro']for k in rows))
            for x in rows:
                x['case']=case;x['period']=label
            ledger.extend(rows)
            details.append(dict(period=label,strategy=rule,case=case,sales=len(rows),
                 win_sales=sum(x['net_micro']>0 for x in rows),forced=sum(x['reason']=='forced'for x in rows),
                 low_stops=sum(x['reason']=='low'for x in rows),net=r.usd(total),dd=r.usd(r.dd(marks)),exposure_hours=sum(x['hours']for x in rows),
                 btc=r.passive(t,'primary',['BTC']),seven=r.passive(t,'primary',d.SYMS),
                 below_wallet_min=sum(x['spent_micro']<420000 for x in rows),early_exhaustion=len(trend)-len(rows)))
    return details,ledger
def average(x):
    values=list(x);return round(mean(values),10)if values else None
def summarise(table,rule,case):
    chosen=[q for q in table if q['strategy']==rule and q['case']==case and q['period']!='continuous']
    if not chosen:return {'strategy':rule,'case':case,'covered':0}
    net=[q['net']for q in chosen]
    a.require(len(net)==len({q['period']for q in chosen}),'duplicate')
    return dict(strategy=rule,case=case,covered=len(net),sufficient=len(net)>=36,positive=sum(j>0 for j in net),
         sales=sum(q['sales']for q in chosen),win_sales=sum(q['win_sales']for q in chosen),
         active_months=sum(q['sales']>0 for q in chosen),forced=sum(q['forced']for q in chosen),
         below_wallet_min=sum(q['below_wallet_min']for q in chosen),early_exhaustion=sum(q['early_exhaustion']for q in chosen),
         mean=average(net),median=round(median(net),9),max_dd=max(q['dd']for q in chosen),without_best=average(sorted(net)[:-1]),
         earlier=average(q['net']for q in chosen if q['period']<'2022-02'),later=average(q['net']for q in chosen if q['period']>='2022-02'),
         vs_btc_at_primary=average(q['net']-q['btc']for q in chosen),vs_seven_at_primary=average(q['net']-q['seven']for q in chosen))
def check():
    lock();r.COINS=d.SYMS
    data,manifest=src.load()
    a.require(manifest==json.loads((DIR/'manifest.json').read_bytes())and len(manifest)==343,'archive inventory')
    table=[];ledger=[];coverage=[]
    for mon in ['continuous']+list(d.DATES[1:]):
        start,stop=(a.ts(2020,2,2),a.ts(2024,2))if mon=='continuous'else nextmonth(mon)
        gap,t=period(start,stop,data,mon);coverage.append(gap)
        if t is None:continue
        details,trades=stats(t,mon);table.extend(details);ledger.extend(trades)
    n=sum(x['covered']for x in coverage[1:])
    a.require(len(coverage)==49 and len(table)==16*(n+int(coverage[0]['covered'])))
    results=[summarise(table,k,c)for k in r.RULES for c in CASES]
    report=dict(total=48,complete=n,continuous=coverage[0],continuous_results=[row for row in table if row['period']=='continuous'],
       warmup=224,archives=len(manifest),truncated=sum(len(q.get('invalid_intervals_ms',()))for q in manifest),
       first=sum(q['covered']for q in coverage[1:25]),second=sum(q['covered']for q in coverage[25:]),
       monthly=results)
    for file,b in [('history.json',(json.dumps(report,indent=2)+'\n').encode()),('Monthly.csv',r.as_csv(table)if table else b''),
                   ('History-coverage.csv',r.as_csv(coverage)),('Monthly-sales.csv',r.as_csv(ledger)if ledger else b'')]:
        a.write_once(DIR/file,b)
    print(n,'complete months','continuous',coverage[0]['covered'],'invalid intervals',report['truncated'],'sales',len(ledger))
    for q in results:
        if q['case']=='primary':print(q)
    return report
if __name__=='__main__':check()
