"""Original Status reasons describe sales. Normalize separately to rejection reasons."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from cross import *
from replay import Book,limits,pack,FrozenExit
from rank import signals
from archive import D
from datetime import date

check(len(problems)==6 and {x[0] for x in problems}=={'Status.csv'} and {x[2] for x in problems}=={'reason'},'unforeseen disagreements')
report('RawComparison.json',encode(summary))
previous={k:v for k,v in records.items()}
normalized=[]
side=[]
for r in mine['Status.csv']:
    y=dict(r)
    if r['state']=='blocked':
        a=mine['Attempts.json'][r['case']]
        ident,day,coin,action,value,prior,cap=a['trigger']
        check(ident==r['case'] and action==r['reason'] and day==r['day'] and coin==r['name'],'ambiguous action type')
        causes=[]
        if value<a['minimum']:causes.append('minimum')
        if value+prior>cap:causes.append('volume')
        check(len(causes)==1,'multiple causes')
        y['reason']=causes[0]
        side.append((ident,day,coin,action,causes[0]))
    normalized.append(y)
action_names='case,day,name,attempted_sale,rejection'
report('Reasons.csv',pack(action_names,side))
header='case,state,day,name,reason'
report('MappedStatus.csv',pack(header,[[y[k] for k in header.split(',')]for y in normalized]))
problems.clear()
equal('Status.csv',normalized,('case',))

# Verify denial counts on completed accounts and event-by-event on stopped accounts.
check(all(int(r['denials'])==0 for r in mine['Summary.csv']),'unexpected ordinary denials')
equal('Denials.csv',[],('case','day','name'))
partial=[]
for case,meta in mine['Attempts.json'].items():
    book=Book(panel,grid,limits(),case)
    when=date.fromisoformat(meta['trigger'][1])
    for t in range((when-book.start).days):
        book.advance(book.start+t*D)
        for dt,c in book.denials:
            if dt!=book.today:continue
            budget=book.settled*775//100000000*10000
            # Reconstruct opening order from that day's preceding settled value and opening sales.
            opening=INITIAL+sum(r.pnl for r in book.sales if r.sold<dt or r.kind in ('rotate','gap'))
            funds=opening*775//100000000*10_000
            gross=funds*10000//(10000+int(case.split('/')[1]))
            previous_day=panel[dt-2*D][c]
            check(gross>=book.minimum[c] and gross>previous_day.low*previous_day.volume*M/100,'volume reason')
            partial.append(dict(case=case,day=str(dt),name=c,reason='volume'))
equal('PartialDenials.csv',partial,('case','day','name'))
bridge=raw(HERE.parent/'Bridge.csv')
check(sha(bridge)=='93cbc31c3b7519e035d47ef8113f2be5d3928e58bab54c0dd3c1f7429b485932','bridge changed')
other['Bridge.csv']=list(csv.DictReader(io.StringIO(bridge.decode('ascii'))))
bridges=[]
for label,rows in bucket(mine['Monthly.csv']).items():
    market=closed=INITIAL
    for row in rows:
        activity=int(row['net'])
        paid=int(row['paid'])
        end_closed=int(row['free'])+int(row['open'])
        check(end_closed==closed+activity-paid,'monthly bridge')
        end_value=int(row['marked'])
        observed=end_value-market+paid
        trace=dict(case=label,month=row['month'],opening_value=market,opening_unrealized=market-closed,
              opening_settled=closed,realized=activity,ending_unrealized=end_value-end_closed,
              change_in_value=observed,paid=paid,end_value=end_value,end_cash=row['free'],end_settled=end_closed)
        check(observed==activity+trace['ending_unrealized']-trace['opening_unrealized'],'opening balance')
        bridges.append(trace)
        market=end_value
        closed=end_closed
equal('Bridge.csv',bridges,('case','month'))
check(not problems,str(problems[:4]))
new=dict(lead=LEAD,review=REPLICA,review_hash=sha(raw(HERE/'resolve.py')),
    tables=records,rows=sum(x['rows'] for x in records.values()),fields=sum(x['fields'] for x in records.values()),
    raw=sha(raw(HERE/'RawComparison.json')),labels=sha(raw(HERE/'Reasons.csv')),
    mapped=sha(raw(HERE/'MappedStatus.csv')),bridge=sha(bridge),disagreements=0,attempts=diagnostics)
print('new',new['rows'],new['fields'],report('Supplement.json',encode(new)))
