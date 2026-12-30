from night_watch import *
from market_snapshot import *
from agents.market import entry_signal,ENTRY_READY
from agents.proof import recent_sale
from agents.risk import rug_issues
from core.outcomes import _quote
from datetime import datetime,timezone
events=snapshot()['rows']
anchor=next(r for r in events if r['cycle']==3666 and r['symbol']=='2099')
require(sha(anchor)=='2f6443df8acd3b9f5d146c80fc8fd5c20e2edc9eefaed2de3da789eb0f53b10d','Changed signal')
require(signals(events,COMPARE).count(anchor)==1,'Not a first signal')
known={(r['cycle'],r['token']):r for r in events if r['pool']==anchor['pool'] and 0<=r['t']-anchor['t']<=3600}
rows=[]
for r in mh.journal(STATE,anchor['t']+3300):
 key=(r['cycle'],sha(r['mint']))
 if key not in known:continue
 a=known[key]
 c=mh.evidence(r)
 assert sha(identity(c))==anchor['pool'] and c.price==a['price'] and r['at']==a['t']
 rc=_quote(r,r['evidence'])
 trigger=entry_signal(c)[0]==ENTRY_READY
 tape=recent_sale(c,a['t'])
 flow=sum(v['vote']=='YES'and v['agent'] in ('WHALE_TRACKER','VOLUME_ANALYST')for v in r['votes'])
 rows.append(dict(cycle=a['cycle'],t=a['t'],lag=round((a['t']-anchor['t'])/60,2),move=round((c.price/anchor['price']-1)*100,2),check=a['checks'],trigger=trigger,sale=tape,quote=rc,amount=a['amount'],raw=c.entry_quote_raw,impact=c.impact_pct,flow=flow,yes=r['yes'],triple=len(a['indicators'])==3,change=c.change_5m,room=a['costs'][0]if a['costs']else None))
rows=list(reversed(rows))

require(len(rows)==len(known)==55 and rows[0]['cycle']==3666 and rows[-1]['cycle']==3786,'Data gap')
require(all(r['room']=='tight' for r in rows),'Costs')
require(not any(r['trigger'] and r['quote']=='covered_within_cap'for r in rows),'Unexpected combined checks')
require([r['cycle']for r in rows if r['quote']=='covered_within_cap']==[3709,3784],'Price count')
marks=[]
for h in (15,60):
 t=anchor['t']+h*60
 b=next(x for x in events if x['pool']==anchor['pool'] and t<=x['stamp']<=x['t']<=t+120 and 0<=x['t']-x['stamp']<=90 and x['price']>0)
 marks.append(dict(id=sha(b),cycle=b['cycle'],t=b['t'],move=round((b['price']/anchor['price']-1)*100,2)))
for r in rows:
 if r['quote']=='covered_within_cap':
  require(r['raw']==500000 and 0<=r['impact']<=1 and r['change']<0,'Unexpected watch result')
 require(r['lag']<=60,'Not an hourly review')
out=dict(anchors={str(a['cycle']):sha(a)for a in known.values()},start=sha(anchor),rows=rows,marks=marks)
dest=ROOT/'night-watch-example.json'
assert dest.resolve()==dest
if dest.exists():require(out==json.loads(dest.read_bytes()),'Different snapshot')
else:
 with dest.open('xb')as file:file.write(json.dumps(out,sort_keys=True,allow_nan=False).encode('ascii'))
print(len(rows),'checks',len(marks),'prices',checksum(dest))
