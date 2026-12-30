"""Harmonize published paper replays. Aggregate each $8 path on its own calendar."""
from pathlib import Path
import csv, json, math, random, statistics, hashlib
from datetime import datetime, timezone
from functools import lru_cache
from collections import defaultdict
from operator import sub
from native import D, S, ok, bounds
BASE=Path(__file__).resolve().parent
TEAMS=BASE/'teams'
PERIODS=['dev','a','b','ab','dec']
L=1e9
U=1e6
ASSIGNMENTS=[
    ('adaptive','Adaptive selector'),('flow','Buyer pressure reversal'),
    ('intraday','Noon range breakout'),('regime','Volatility regime switch'),
    ('reversion','Weekly VWAP recapture'),('trailing','Momentum with trailing exit'),
    ('trend','Slow channel'),('volatility','Compressed range breakout'),
    ('creative-council','15 voters · 13 required'),('creative-council:comparison12','12 voters · 10 required'),
    ('creative-judge','Four-role judge'),('creative-judge:proponent','Proposer alone'),
    ('creative-time','Recovery on lighter volume'),('creative-entropy','Distributed momentum'),
    ('creative-calendar','Monthly pullback'),('creative-calendar:control','Monthly blind control')]
def utc(t):
    return datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%d %H:%M')
@lru_cache(None)
def read(p):
    return json.loads(p.read_text(encoding='utf-8-sig'))
@lru_cache(None)
def rows(p):
    with p.open(encoding='utf-8-sig',newline='')as f:return list(csv.DictReader(f))
def extract_csv(t,p,key='',case='primary'):
    name={'micro_in':'cash_in','micro_out':'cash_out','lamports':'raw','network_usd':'fee','net_usd':'net'}
    def typed(k,v):
        if k in {'signal','buy','sell','cash_in','cash_out','raw','gas_left','cash_left'}:return int(v)
        if k in {'fee','net','entry','exit','deposit'}:return float(v)
        return v
    return [{name.get(k,k):typed(name.get(k,k),v)for k,v in r.items()}
        for r in rows(t/'trades.csv')if r['period']==p and r['case']==case and r.get('size',key)==key]
def fetch(team,variant,p):
    t=TEAMS/team
    if team=='adaptive':
        cases=read(t/'comparisons.json')[p]['cases']
        return extract_csv(t,p),cases
    if team=='creative-council':
        n='12'if variant=='comparison12'else '15'
        return extract_csv(t,p,n),read(t/'audit.json')[p]['panels'][n]
    if team=='creative-judge':
        d=read(t/('ledger-'+p+'.json'))['proponent'if variant else 'judge']
    elif team=='creative-entropy':d=read(t/('ledger-'+p+'.json'))
    else:
        d=read(t/'ledger.json')
        d=d.get('periods',d)[p]
        if team=='creative-calendar':d=d['blind'if variant else 'calendar']
    cases=d.get('cases',d)
    return cases['primary']['trades'],cases
def near(a,b):return a is not None and b is not None and abs(a-b)<1e-8
def audit(trades,summ,p,key):
    lo,hi=bounds(p)
    last=lo-S-1;fees=0;earn=0;wins=0;peak=0;dd=0;max_net=-math.inf
    daily=[0.] *((hi-lo)//D)
    first=read(BASE/('native-'+p+'.json'))['hold']['trades'][0]
    cash=None
    gas=10_000_000
    for i,x in enumerate(trades):
        typ=(key,p,i)
        ok(lo<=x['signal']<x['buy']<x['sell']<=hi and last<x['signal'] and x['buy']==x['signal']+S,('sequence',typ))
        ok(420000<=x['cash_in']<=820000 and x['cash_out']>=0 and x.get('deposit',0)==0,('funding',typ))
        ok(x['cash_in']/U+804475/L*x['entry']<=.82+1e-8,('cap',typ))
        ok(near(x['fee'],(x['entry']+x['exit'])*.00005),('fees',typ))
        ok(near((x['cash_out']-x['cash_in'])/U-x['fee'],x['net']),('pnl',typ))
        ok(abs((x['cash_in']/U)/x['entry']*.999*L-x['raw'])<=1.0000001,('raw',typ))
        ok(abs(x['raw']/L*x['exit']*.999*U-x['cash_out'])<=1.0000001,('settlement',typ))
        if cash is None:
            # The common hold baseline uses the identical calendar-open valuation.
            cash=first['cash_left']-first['cash_out']+first['cash_in']
        ok(x['cash_in']/U+804475/L*x['entry']<=(cash/U+gas*x['entry']/L)*.1+1e-8,('equity',typ))
        ok(gas-804475>=1_150_000 and cash>=x['cash_in'],('reserves',typ))
        cash+=x['cash_out']-x['cash_in'];gas-=100000
        ok(x.get('cash_left',cash)==cash and x.get('gas_left',gas)==gas,('cash balance',typ))
        last=x['sell']
        daily[(last-lo-1)//D]+=x['net']
        fees+=x['fee'];earn+=x['net'];wins+=int(x['net']>0);max_net=max(max_net,x['net'])
        peak=max(peak,earn);dd=max(dd,peak-earn)
    ok(near(earn,summ['net'])and wins==summ['wins'] and len(trades)==summ['n'],('ledger',key,p))
    ok(near(earn-(max_net if trades else 0),summ['no_best']),('remove best',key,p))
    return dict(fees=fees,before_network=earn+fees,drawdown=dd,daily=daily)
def add(trades,cases,summ,p,key):
    r=audit(trades,summ,p,key)
    ok(near(cases['primary']['net'],summ['net'])and near(cases['stress']['net'],summ['stress']),('cases',key,p))
    principal=sum(x['cash_in']for x in trades)/U
    sale=sum(x['cash_out']for x in trades)/U
    return dict(**{k:summ[k]for k in ('n','wins','net','stress','no_best')},**r,
          turnover=principal,receipts=sale,vs_idle=cases['primary'].get('vs_idle'),
          marked=cases['primary'].get('ending_dollars'),idle=cases['primary'].get('passive_dollars'),
          required=cases.get('reserve',{}).get('n'),limits=cases.get('limits',{}).get('net'),trades=trades)
def collect(allow_partial=False):
    book={}
    for p in PERIODS:
        native=read(BASE/('native-'+p+'.json'))
        for i,(name,cases)in enumerate(zip(native['names'],native['trials'])):
            key='n'+str(i)
            a=book.setdefault(key,dict(name=name,group='Original',plan='Native.md',periods={}))
            v=cases['primary']
            s=dict(n=v['n'],wins=v['win'],net=v['net'],stress=cases['stress']['net'],no_best=v['no_best'])
            a['periods'][p]=add(v['trades'],cases,s,p,key)
        for key,name in ASSIGNMENTS:
            team,_,variant=key.partition(':')
            fn=TEAMS/team/((variant or 'summary')+'.json')
            if allow_partial and not fn.is_file():continue
            js=read(fn);summ=js['periods'][p]
            a=book.setdefault(key,dict(name=name,group='Creative'if team.startswith('creative')else'Team',
                plan='teams/'+team+'/README.md',method=js['method'],periods={}))
            trades,cases=fetch(team,variant,p)
            a['periods'][p]=add(trades,cases,summ,p,key)
    return book

def null_max(days,block=7,n=10000,seed=19):
    """Same circular blocks across rules. Day of exit records closed P&L including fees."""
    span=len(days[0])
    ok(all(len(y)==span and all(math.isfinite(f)for f in y)for y in days),'panels')
    ok(0<block<=span and n>=20,'resample')
    sums=list(map(sum,days));maximum=max(sums)
    randoms=random.Random(seed)
    whole,rest=divmod(span,block)
    def totals(b):
        return [tuple(sum((col+col)[i:i+b]) for col in days) for i in range(span)]
    full,extra=totals(block),totals(rest)
    samples=[];unadjusted=[0]*len(days)
    for _ in range(n):
        blocks=randoms.choices(full,k=whole)
        if rest:blocks.append(randoms.choice(extra))
        centered=list(map(sub,map(sum,zip(*blocks)),sums))
        samples.append(max(centered))
        for j,(draw,total)in enumerate(zip(centered,sums)):
            unadjusted[j]+=draw+1e-12>=total
    samples.sort()
    exceed=sum(x+1e-12>=maximum for x in samples)
    return dict(block=block,draws=n,seed=seed,span=span,observed=maximum,at_least=exceed,share=(exceed+1)/(n+1),
             mid=samples[n//2],p95=samples[math.ceil(n*.95)-1],single=[(y+1)/(n+1)for y in unadjusted])
def full_diagnostic(book,period='ab'):
    obj={key:s['periods'][period] for key,s in book.items()}
    win=max(obj,key=lambda k:obj[k]['net'])
    included=list(obj.keys())
    nulls=[]
    for b in [7,3,14,28]:
        r=null_max([s['daily']for s in obj.values()],b)
        r['unadjusted']=dict(zip(included,r.pop('single')))
        nulls.append(r)
    return dict(period=period,keys=included,largest=win,diagnostics=nulls)
if __name__=='__main__':
    import sys
    b=collect('partial'in sys.argv)
    for k,a in b.items():
        z=a['periods']['ab']
        print(k,z['n'],round(z['net'],5),round(z['stress'],5),z['required'])
    if 'check'not in sys.argv:
        j=full_diagnostic(b)
        print(j['largest'],[round(t['share'],4)for t in j['diagnostics']])
        (BASE/'joint-diagnostic.json').write_text(json.dumps(j,sort_keys=True,indent=2)+'\n',encoding='utf-8')

