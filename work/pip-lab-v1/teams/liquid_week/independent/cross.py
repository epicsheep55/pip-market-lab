"""Post-score reconciliation of partial cases, exposure, calendar cuts and denials."""
import sys,io,csv,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import HERE,D,U,raw,sha,encode,check,load,date,report
from rank import signals
from replay import INITIAL,M
from fractions import Fraction as Q
from collections import Counter,defaultdict
from math import floor

LEAD='6779df5e027a27745a4ca7ecaf6e566d2b6ccd4ee72488f39c1268cbdf3778c5'
REPLICA='3dd0931069b1f203ded248306c958e94256d58f8ba2057eb534d4f36f189be29'
own=raw(HERE/'Run.json')
lead=raw(HERE.parent/'Receipt.json')
check(sha(own)==REPLICA and sha(lead)==LEAD,'receipt changed')
ours=json.loads(own)
theirs=json.loads(lead)
check(ours['review']==theirs['replica_pin'] and ours['lead']==theirs['seal'],'seals')
def readset(base,hashes):
    data={}
    for key,pin in hashes.items():
        payload=raw(base/key)
        check(pin==sha(payload),'source changed '+key)
        if key.endswith('.csv'):
            data[key]=list(csv.DictReader(io.StringIO(payload.decode('ascii'))))
        else:
            data[key]=json.loads(payload)
    return data
mine=readset(HERE,ours['outputs'])
other=readset(HERE.parent,theirs['files'])
panel=load()
records={}
problems=[]
def equal(filename,computed,fields):
    def index(rows):
        data={tuple(r[k] for k in fields):{a:str(b) for a,b in r.items()} for r in rows}
        check(len(data)==len(rows),'duplicates '+filename)
        return data
    a=index(computed)
    b=index(other[filename])
    check(set(a)==set(b),'key discrepancy '+filename)
    nh=0
    for key,r in a.items():
        check(set(r)==set(b[key]),'columns '+filename)
        for name,v in r.items():
            nh+=1
            if v!=b[key][name]:
                problems.append((filename,key,name,v,b[key][name]))
    records[filename]=dict(rows=len(a),fields=nh)

for n,k in (('Status',('case',)),('PartialDaily',('case','day')),
            ('PartialSales',('case','bought','name')),('PartialWeekly',('case','day'))):
    equal(n+'.csv',mine[n+'.csv'],k)

blocks=[]
diagnostics=[]
for case,data in sorted(mine['Attempts.json'].items()):
    prior=[r for r in mine['PartialDaily.csv'] if r['case']==case][-1]
    k,day,c,reason,value,same,allow=data['trigger']
    date0=date.fromisoformat(day)
    reference=panel[date0-2*D][c]
    low=floor(reference.volume*reference.low*M/100)
    high=floor(reference.volume*reference.high*M/100)
    check(k==case and allow==low and prior['day']==str(date0-D),'failed partial')
    why='minimum' if value<data['minimum'] else 'volume'
    blocks.append(dict(case=case,day=day,name=c,reason=reason,blocked=why,bought=data['admission_date'],
        debit=data['debit'],gross=value,prior=same,cap=low,max_cap=high,held=data['at_attempt'],
        settled_before=int(prior['cash'])+int(prior['open_debit'])))
    diagnostics.append(dict(case=case,gross_micro=value,required_min_micro=data['minimum'],
        upper_cap_micro=high,below_minimum=value<data['minimum'],above_maximum=value+same>high))
equal('Blocks.csv',blocks,('case',))
grid=signals(panel)
bc=[]
inp=[]
for day in mine['Ambiguity.csv']:
    d=date.fromisoformat(day['day'])
    f=grid(d)
    lo=min(f.bounds[c][0] for c in f.conservative)
    hi=max(f.bounds[c][1] for c in U if c not in f.conservative)
    options=day['possible'].replace('[]','(cash)').replace(' | ','|')
    bc.append(dict(window=day['clock'],day=str(d),certain=day['confirmed'],
        groups=day['groups'],choices=day['targets'],possible=options,lower_top_six=' '.join(f.conservative),
        gap_n=(lo-hi)*2*(10**16)))
    for c,(low,high,mid) in f.bounds.items():
        ratio=f.returns[c]
        inp.append(dict(window=day['clock'],day=str(d),name=c,lower_2=low*2*10**16,upper_2=high*2*10**16,
            midpoint_4=mid*4*10**16,relative_n=ratio.numerator,relative_d=ratio.denominator))
equal('Bounds.csv',bc,('window','day'))
equal('Inputs.csv',inp,('window','day','name'))

def bucket(rows):
    by=defaultdict(list)
    for r in rows:by[r['case']].append(r)
    return by

def net(r):return int(r['credit'])-int(r['debit'])
def cost(r):return int(r['debit'])-int(r['principal'])+int(r['gross'])-int(r['credit'])
def highwater(values):
    peak=INITIAL
    day0='start'
    worst=0;pair=('start','none')
    rate=Q(0)
    for day,mark in values:
        if mark>peak:
            peak=mark;day0=day
        if peak-mark>worst:
            pair=(day0,day);worst=peak-mark
        rate=max(rate,Q(peak-mark,peak))
    return peak,worst,rate,pair
mon=[]
ck=[]
assets=[]
risk=[]
daily=bucket(mine['Daily.csv'])
sales=bucket(mine['Sales.csv'])
for label,closes in daily.items():
    events=sales[label]
    sorted_month={}
    curve=[]
    paid=0
    for day in closes:
        paid+=int(day['paid'])
        c=int(day['cash'])
        v=int(day['open_debit'])
        m=int(day['marked'])
        curve.append((day['day'],c+v+paid,m+paid))
        sorted_month[day['day'][:7]]=(day,paid)
    months=[]
    last_mark=INITIAL
    for ym,(row,p) in sorted_month.items():
        selected=[s for s in events if s['sold'].startswith(ym)]
        tally=dict(case=label,month=ym,net=sum(net(s) for s in selected),
             cost=sum(cost(s) for s in selected),sales=len(selected),
             ordinary=sum(s['reason']!='final' for s in selected),
             stops=sum(s['reason'] in ('stop','gap') for s in selected),
             cash=int(row['cash']),debit=int(row['open_debit']),
             settled=int(row['cash'])+int(row['open_debit']),paid=int(row['paid']),
             all_paid=p,marked=int(row['marked']),marked_net=int(row['marked'])+p-last_mark,
             held=row['held'])
        months.append(tally)
        last_mark=int(row['marked'])+p
    mon.extend(months)
    for title,group in [('year',months[:12]),('next4',months[12:16]),('first16',months[:16]),
                         ('beyond',months[16:]),('total',months)]:
        best=max(group,key=lambda x:x['net'])
        worst=min(group,key=lambda x:x['net'])
        sums={c:sum(y[c] for y in group) for c in ('net','cost','sales','ordinary','stops','marked_net','paid')}
        ck.append(dict(case=label,period=title,first=group[0]['month'],last=group[-1]['month'],
             months=len(group),goal=4000*M*len(group),gap=sums['net']-4000*M*len(group),
             up=sum(x['net']>0 for x in group),down=sum(x['net']<0 for x in group),
             hit=sum(x['net']>=4000*M for x in group),paid_full=sum(x['paid']==4000*M for x in group),
             best=best['month'],best_net=best['net'],worst=worst['month'],worst_net=worst['net'],
             cash=group[-1]['cash'],settled=group[-1]['settled'],marked=group[-1]['marked'],**sums))
    for c in U:
        subset=[s for s in events if s['name']==c]
        assets.append(dict(case=label,name=c,sales=len(subset),cost=sum(map(cost,subset)),
                           wins=sum(net(r)>0 for r in subset),profit=sum(map(net,subset))))
    bad=min(events,key=net)
    good=max(events,key=net)
    r=dict(case=label,max_positions=max(len(r['held'].split()) for r in closes),
          worst_net=net(bad),worst_name=bad['name'],worst_day=bad['sold'],
          best_net=net(good),best_name=good['name'],best_day=good['sold'],
          gaps=sum(s['reason']=='gap' for s in events),loss_gt_15pct=sum(-net(s)*100>15*int(s['debit']) for s in events),
          min_ticket=min(int(s['debit']) for s in events),max_ticket=max(int(s['debit']) for s in events))
    for pos,concept in [(1,'settled'),(2,'marked')]:
        hi,loss,frac,timing=highwater((row[0],row[pos]) for row in curve)
        r['high_'+concept]=hi
        r[concept+'_dollar']=loss
        r[concept+'_pct_n']=frac.numerator
        r[concept+'_pct_d']=frac.denominator
        r[concept+'_peak'],r[concept+'_trough']=timing
    risk.append(r)

equal('Monthly.csv',mon,('case','month'))
equal('Checkpoints.csv',ck,('case','period'))
equal('Assets.csv',assets,('case','name'))
equal('Risk.csv',risk,('case',))
decision=[]
def verdict(cond):return 'unknown' if cond is None else str(cond).lower()
path={r['case']:r for r in mine['Summary.csv']}
for label in path:
    if not label.endswith('/liquid'):continue
    c=path[label]
    def ident(k):return label.rsplit('/',1)[0]+'/'+k
    out=dict(case=label,sales=verdict(int(c['ordinary'])>=100),positive=verdict(int(c['net'])>0))
    for mode in ('matched','all','hold'):
        k=ident(mode)
        out[mode]=verdict(int(c['net'])>int(path[k]['net']) if k in path else None)
    for mode in ('liquid','skip','drop','low'):
        refs=[x for x in ck if x['case']==ident(mode)]
        out['goal_'+mode]=verdict(all(r['net']>=r['goal'] for r in refs) if refs else None)
    grades=[v for k,v in out.items() if k!='case']
    out['research']='false' if 'false' in grades else ('unknown' if 'unknown' in grades else 'true')
    r=next(i for i in ck if i['case']==ident('pay') and i['period']=='total')
    out['full_pay']=verdict(r['months']==r['paid_full'])
    out['income']=verdict(out['full_pay']=='true' and out['research']=='true')
    decision.append(out)
equal('Decision.csv',decision,('case',))
summary=dict(tables=records,rows=sum(x['rows'] for x in records.values()),
    fields=sum(x['fields'] for x in records.values()),lead=LEAD,review=REPLICA,denial=diagnostics,
    disagreements=len(problems),examples=problems[:10],checker=sha(raw(HERE/'cross.py')))
print(records,summary['rows'],summary['fields'],len(problems),problems[:6])
if not problems:
    print(report('Supplement.json',encode(summary)))
