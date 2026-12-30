"""Build a read-only replay workbook from pinned, independently studied public tables."""
from pathlib import Path
from decimal import Decimal
from datetime import datetime, timezone
from hashlib import sha256
import csv, json, sys
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
ROOT=LAB.parents[1]
DATA='66ca0dd8950fc967898563dda1b058b59f85161a14ead02aa4042e7d1d239385'
CASH=8000000
def check(c):
    if not c:raise ValueError('Reconciliation failed')
def h(b):return sha256(b).hexdigest()
def source(p,expected):
    check(p.resolve()==p and p.is_relative_to(LAB))
    b=p.read_bytes()
    check(h(b)==expected)
    return b
MAN=json.loads(source(HERE/'Inputs.json',DATA))
def get(n):
    b=source(LAB/n,MAN[n])
    if n.endswith('.csv'):return list(csv.DictReader(b.decode().splitlines()))
    return json.loads(b)if n.endswith('.json') else b
def fresh(p,b):
    check(p.resolve()==p and p.is_relative_to(ROOT) and p.parent.is_dir())
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(p.read_bytes()==b)

def ts(s):return int(datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp())
def stats(s,r):
    check(len(r)==s['count'] and s['wins']==sum(t[4]>0 for t in r))
    check(s['gross']==sum(t[3] for t in r))
    check(CASH+sum(t[4] for t in r)==s['last']==s['ys'][-1][1])
    check(s['last']-CASH-s['gross']==-s['fees'])
    check(s['last']-CASH-max([0]+[t[4] for t in r])==s['trim'])
    check(all(t[2]>=t[1] and t[4]<=t[3] and t[3]-t[4]>=2*s['flat'] for t in r))
    check(all(a[0]<b[0] for a,b in zip(s['ys'],s['ys'][1:])))
    s.update(rows=r,budget=CASH,gwin=sum(t[3]>0 for t in r),fixed=len(r)*2*s['flat'])
    return s

def cross():
    ledgers=get('teams/vibe_cross/Ledger.json')
    daily=get('teams/vibe_cross/Daily.csv')
    totals=get('teams/vibe_cross/Summary.json')['windows']
    result={}
    for a in totals:
        if a['rule']!='sma':continue
        year=a['year']
        c=a['case']
        pick=lambda z:z['case']==c and int(z['year'])==year
        rows=[['BTC',ts(z['entry_date']),ts(z['exit_date']),z['gross'],z['net'],z['reason']]for z in ledgers if pick(z) and z['rule']=='sma']
        own=[z for z in daily if pick(z) and z['rule']=='sma']
        hold=[z for z in daily if pick(z) and z['rule']=='hold']
        check(len(own)==len(hold)==a['days'] and all(p['date']==q['date'] for p,q in zip(own,hold)))
        chart=[[ts(p['date']),int(p['equity']),int(q['equity'])]for p,q in zip(own,hold)]
        baseline=next(z for z in totals if pick(z) and z['rule']=='hold')
        check(chart[-1][2]==baseline['ending'] and a['below_min_buys']==a['closed']==a['below_min_sales'])
        s=dict(count=a['closed'],wins=a['wins'],fees=a['cost'],gross=a['gross'],flat=a['fixed'],
               last=a['ending'],trim=a['net_without_best'],hold=baseline['ending'],ys=chart,
               dd=a['max_drawdown']['signed_percent'],stops=a['exits']['stop'])
        result.setdefault(str(year),{})[c]=stats(s,rows)
    return result

def breeze():
    trades=get('teams/breezy_check/Sales.csv')
    result={}
    for a in get('teams/breezy_check/Results.json')['paths']:
        c=a['case']
        w=a['window']
        check(a['unresolved'] is None and a['sale_credits']-a['buy_debits']==a['net'])
        selected=[t for t in trades if t['case']==c and t['window']==w]
        chart=[[a['left_utc'],CASH]]
        rows=[]
        for t in selected:
            g=int(t['gross_pnl'])
            n=int(t['net_pnl'])
            check(int(t['stake'])==620000 and int(t['cash'])==chart[-1][1]+n)
            chart.append([int(t['sale']),int(t['cash'])])
            rows.append([t['symbol'],int(t['entry']),int(t['sale']),g,n,t['reason']])
        s=dict(count=a['sales'],wins=a['wins'],fees=a['fixed']+a['other_cost'],gross=a['gross'],flat=a['fee'],
                last=a['cash'],trim=a['without_best'],hold=CASH+a['controls']['first'],ys=chart,draw=a['draw'],
                start=a['left_utc'],until=a['end_exclusive_utc']-1,first=a['first_symbol'])
        result.setdefault(w,{})[c]=stats(s,rows)
    return result

def jev():
    priced=get('jev_replay/Recorded.json')
    ledgers=get('jev_replay/Results.json')
    draws=get('fair_draw/Results.json')
    result={}
    for k,z in enumerate(ledgers['periods']):
        result[z['half']]={}
        for mode in ('standard','stress'):
            item=z['accounts'][mode]
            book=priced[k][mode]
            a=item['summary']
            chart=[[book[0]['t'],CASH]]
            rows=[]
            for r in book:
                check(r['before']==chart[-1][1] and r['after']==r['before']+r['net'])
                chart.append([r['t']+1200,r['after']])
                rows.append([r['symbol'],r['t']+300,r['t']+1200,r['raw'],r['net'],'time'])
            check(item['end_cash']==(None if item['status']=='unknown' else chart[-1][1]))
            s=dict(count=a['sales'],wins=a['net_wins'],fees=a['fixed']+a['rate_and_rounding'],gross=a['gross'],flat=book[0]['fixed']//2,
                last=a['last_cash'],trim=a['best_removed'],ys=chart,status=item['status'],stop=item['blocked_on'],
                minimum=(620000+book[0]['fixed'])*10,final=item['end_cash'])
            if item['status']=='size_limit':check(s['last']<s['minimum'])
            if mode=='standard':
                q=draws['cases'][k]['tests']['standard']
                check(q['pick']==sum(r[4] for r in rows[:100]))
                s['draws']=dict(best=CASH+q['maximum'],mean=CASH+q['expected'],pick=CASH+q['pick'],ahead=q['simulated']['ahead'])
            result[z['half']][mode]=stats(s,rows)
    return result

def bees():
    h=get('teams/beebots/Comparison.json')['hourly']
    values=get('teams/beebots/beebots-30-days-hourly.csv')
    result={}
    for actor in ('total','breezy','bizzy','boozy'):
        m=h['marksCents'][actor]
        points=[[ts(r['hour_utc']),int(Decimal(r[actor+'_usd'])*1000000)]for r in values]
        gaps=[(a[0],b[0]) for a,b in zip(points,points[1:])if b[0]-a[0]>3600]
        check(len(points)==632 and points[-1][1]==m['last']*10000 and points[0][1]==m['first']*10000)
        check(gaps==[(ts(g['from']['hour']),ts(g['to']['hour']))for g in h['gaps']])
        check([(r-l)//3600 for l,r in gaps]==[15,76])
        result[actor]={'marks':dict(ys=points,budget=m['nominal']*10000,last=points[-1][1],observed=h['observed'],
            expected=h['expected'],missing=h['missing'],gaps=gaps)}
    return result

def payload():
    return dict(vibe=cross(),breezy=breeze(),jev=jev(),bees=bees())
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site)
    x=payload()
    for t,g in x.items():print(t,[s['last'] for a in g.values()for s in a.values()])
    o=(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
    fresh(HERE/'Cases.json',o)
    print(h(o),len(o))
