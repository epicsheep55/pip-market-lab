"""Check the archived dec31b scores from research records only."""
import hashlib
import json
from pathlib import Path
import re
import sys

if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
    raise SystemExit("Run Python 3.12 -B -I -S without optimization")

here=Path(__file__).resolve().parent
lab=here.parents[2]
p=lab/'pulse33'
op=p/'operator'
r=op/'roadmap'
e=r/'dec31b'

def read(x):return x.read_text(encoding='utf-8-sig')
def load(x):return json.loads(read(x))
def sha(x):return hashlib.sha256(x.read_bytes()).hexdigest()

assert sha(e/'Roadmap.html')=='3bde4e8860b817c6314833cfbd5cdc501e16984ea2e2af3281cf0d0d3da28071'
import csv
from decimal import Decimal as D
html=read(e/'Roadmap.html')
ev=load(e/'Evidence.json')
assert sha(e/'Roadmap.html')==load(e/'Published.json')['sha256']==load(e/'Ready.json')['sha256']
assert sha(r/'final4b/Roadmap.html')==load(e/'Published.json')['base']
model=json.JSONDecoder().raw_decode(html.split('const model=')[1])[0]
steps=load(lab/'progress50/steps/Next.json')['steps']
def keys(xs):return [[s['gone'],s['n']] if 'gone' in s else None for s in xs]
assert keys(steps)==keys(model['steps'])==ev['gates']==load(p/'evidence50/roadmap/Result.json')['formal_score']
print('gates',ev['gates'])
scores={name:(int(v),int(n)) for name,n,v in re.findall('role="progressbar" aria-label="(.*?)" aria-valuemin="0" aria-valuemax="(.*?)" aria-valuenow="(.*?)"',html)}
assert len(scores)==20
sizes=load(op/'later/Sizes.json')
assert not any(all(s['votes'].values())for s in sizes['attempts'])
assert all(s['event']=='entry_refused' for s in sizes['attempts'])and sizes['paper_sales']==0
cases=list(csv.DictReader(read(lab/'progress50/ideas/round61/Durations.csv').splitlines()))
assert model['steps'][1]['todo'][2][1]=='Check both price feeds over the same dates'
assert sum(int(c['passed'])for c in cases if c['window']=='restart')==8
assert sum(int(c['passed'])for c in cases if c['window']=='full')==0
repeat=load(lab/'progress50/evidence/round61/Result.json')['full_vs_restart']
assert sum(x['restart']for x in repeat.values())==sum(x['matching_flows']for x in repeat.values())==60
later=load(op/'later/Monthly.json')
choices=load(op/'later/targets.json')
agree=load(op/'later/Agreement.json')
m=later['accounts']
assert set(m)==set(choices)and all(sorted(row)==later['months']for row in choices.values())
assert all(set(fees)=={'5','20'} for fees in m.values())
for fees in m.values():
 for side in fees.values():
  assert [a['month'] for a in side['months']]==later['months']
  opening=40000
  for a in side['months']:
   assert abs(a['closing']-opening-a['net'])<1e-6
   opening=a['closing']
assert sum(len(v)for v in choices.values())==agree['verified_monthly_targets']==32
assert sum(len(b['months'])for v in m.values()for b in v.values())==agree['month_results']==64
assert max(m,key=lambda k:m[k]['5']['avg'])=='defensive'
d=[x['net']for x in m['defensive']['5']['months']]
print('defensive',sum(d)/len(d),sum(d)-max(d),max(d))
assert max(d)<4000
old=load(op/'paper/forward/Result.json')
fixed=[a for a in old['rows'] if a['group']=='fixed']
priced=[a for a in fixed if a['status']=='priced']
assert old['received']==['a1','a2','b1','b2','c2']
assert sum(a['status']=='unpriced exit'for a in fixed)==1
assert sum(a['status']=='no observation'for a in fixed)==4
assert len(fixed)==12
money=lambda a,b:D(b)/D(a)*D('0.9995')-D('1.0005')
net=sum(money(x['ask'],x['bid']) for x in priced)
assert abs(net-D(ev['net_if_priced']))<D('0.000000001')
print('seven total',net)
hist=load(op/'paper/history/Result.json')['pairs']
assert len(hist)==len(set(x['day']for x in hist))==20
assert sum(money(x['entry']['ask'],x['exit']['bid'])>0 for x in hist)==5
conn=read(op/'paper/Connection.md')
assert 'Alpaca Paper Trading, reconnected app' in conn and 'Alpaca Trading API' in conn and 'Both paper data paths responded' in conn
jobs=load(op/'Ten.json')['jobs']
assert len(jobs)==len({a['name']for a in jobs})==10
assert min(x['finished_ns']for x in jobs)-max(x['began_ns']for x in jobs)==45025700
assert load(op/'TenCheck.json')==load(p/'evidence50/ten/TenProof.json')
pr=ev['progress31']
yr=op/'yearend'
assert pr['asof']=='2026-12-30T22:10:17Z' and pr['asof']<'2026-12-31T08:00:00Z'
assert pr['us_freeze']==sha(yr/'Frozen.json') and pr['controls']==sha(yr/'Preflight.json')
pre=load(yr/'Preflight.json')
assert pre['fictional_only'] and pre['orders']==pre['market_calls']==0 and len(pre['checks'])==75
tw=p/'validation/portfolio/Result.json'
assert sha(tw)==pr['tw_selection']
basket=load(tw)['picks']
assert len({v['symbol']for v in basket})==10 and all(v['target_price']is None for v in basket)
assert pr['news']==pr['readings']==pr['closes']==pr['fixed']==0
plan=read(yr/'Plan.md')
assert '15:00 inclusive and 15:03 exclusive UTC' in plan and '20:00 inclusive and 20:03 exclusive UTC' in plan and 'AAPL, AMZN, GOOGL and NVDA' in plan
income=load(r/'Income.json')
assert ev['income']==sha(r/'Income.json') and all(sha(p/name/'Result.json')==h for name,h in income['source_sha256'].items())
stocks=load(p/'ideas/Result.json')['accounts']['40000']
coins=[x for x in load(p/'robustness/Result.json')['cases'] if D(x['budget_usd'])==40000]
avg=[(D(str(a['cash']))-40000)/a['months'] for s in stocks.values() for a in s.values()] + [D(a['monthly_net_usd'])for a in coins if a['status']!='withheld']
assert len(coins)==20 and sum(v['status']=='withheld' for v in coins)==2 and sum(v==0 for v in avg)==8
print('Max month average',max(avg))
std=stocks['standard']['strategy']
stress=stocks['stress']['strategy']
want={
    'Market checks':tuple(ev['gates'][0]),
    'Verified paper sales':tuple(ev['gates'][3]),
    '$4,000 months':(sum(x>=4000 for x in d),len(d)),
    'Offline reader tests':(len(pre['checks']),75),
    'Taiwan closes':(sum(x['target_price']is not None for x in basket),len(basket)),
    'US readings':(pr['readings'],2),
    'News pair':(pr['news'],1),
    'Fixed stocks':(pr['fixed'],4),
    'Monthly choices':(agree['verified_monthly_targets'],len(m)*4),
    'Account results':(agree['month_results'],len(m)*4*2),
    'Alpaca readings':(len(old['received']),len(old['pairs'])*2),
    'Timed intervals':(sum(x['interval_valid']for x in old['pairs']),len(old['pairs'])),
    'Paper connections':(2,2),
    'Parallel tests':(sum(a['reference_equal']for a in jobs),len(jobs)),
    'Earlier Apple samples':(sum(a['state']=='pair' for a in hist),len(hist)),
    'Stock examples':(len(priced),len(fixed)),
    'News comparisons':(sum(x['priced_pair']for x in old['pairs']),len(old['pairs'])),
    'Full tests at target':(sum(x>=4000 for x in avg),len(avg)),
    'Months at target':(std['months_at_least_4000'],std['months']),
    'With higher costs':(stress['months_at_least_4000'],stress['months'])
}
assert scores==want,[(k,v,want[k]) for k,v in scores.items()if v!=want[k]]
print('passed',len(want),
    'bars',len(steps),
    'gates',sha(e/'Roadmap.html'))
links=re.findall(r'\]\(([^)]+)\)',read(here/'Sources.md'))
assert all((here / path).resolve().is_file() for path in links)
print('Verified',len(links),'report links')
