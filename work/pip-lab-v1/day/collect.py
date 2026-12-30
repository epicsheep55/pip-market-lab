"""Saved, aggregate-only market ballots. No recommendation or access to wallet state."""
from pathlib import Path
from collections import Counter
import time,sys,hashlib,json,re
DAY=Path(__file__).resolve().parent
LAB=DAY.parent
G=LAB/'teams/gate_causes'
ORIGINAL='44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d'
CLASS='088d2799e3ac075ccaf1d4465e7e7daa80a309c9ac282b01bcd7c2b71bd6c785'
CODE='873b3dc391c6475bc34d3284b84644561d76b827486a7630d5423d6b70d659c1'
START=1798416000
def check(value,label='invalid counts'):
    if not value:raise ValueError(label)
def sha(b):return hashlib.sha256(b).hexdigest()
def blob(f):
    check(f==f.resolve()and f.is_file()and f.is_relative_to(LAB)and 0<f.stat().st_size<=2_000_000)
    return f.read_bytes()
def confirmed(f,pin):
    b=blob(f)
    check(sha(b)==pin,'digest '+f.name)
    return json.loads(b)
check(sha(blob(G/'classifier.py'))==CODE)
sys.path.insert(0,str(G))
import classifier as gate
sys.path.pop(0)
check(Path(gate.__file__).resolve()==G/'classifier.py')
reader=gate.visits()
periods=list(reader.INTERVALS)
for i in range(9):
    a=START+19800+i*7200
    periods.append((a,min(a+7200,START+82800)))
check(periods[0][0]==START-3000 and periods[-1][1]==START+82800)
check(all(t[1]==u[0]for t,u in zip(periods,periods[1:])))
def guard():
    check(confirmed(G/'Frozen.json',CLASS)['design']==gate.manifest(),'source changed')
    p=confirmed(LAB/'visits/Design.json',ORIGINAL)
    check(reader.enc(p['plan'])==reader.enc(reader.design()),'parser changed')
def design():
    return dict(original=ORIGINAL,gate=CLASS,periods=periods,files={p:sha(blob(DAY/p))for p in ('Plan.md','collect.py','test_collect.py')})
def write(name,value):
    p=DAY/name
    check(p==p.resolve()and p.parent==DAY)
    b=reader.enc(value)+b'\n'
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    check(blob(p)==b,'changed result')
    return sha(b)
def design_ok(pin):
    v=confirmed(DAY/'Design.json',pin)
    check(reader.enc(v['method'])==reader.enc(design())and v['utc']<periods[5][0])
def fixed_only(x):
    if type(x)is dict:
        for k,v in x.items():
            check(type(k)is str and re.fullmatch(r'[a-zA-Z_0-9]{1,60}',k))
            fixed_only(v)
    elif type(x)is list:
        for y in x:fixed_only(y)
    else:check(x is None or type(x)is int and 0<=x<=2_000_000_000)
def validate(i,v,g):
    a,b=periods[i]
    check(v['start']==a and v['end']==b)
    fixed_only(v);fixed_only(g)
    for k in ('all','seven','mandatory_except_holder'):
        d=v[k];y=g[k];q=y['totals']
        hist=d['histogram']
        check(len(hist)==13 and sum(hist)==d['rows']==q['rows'])
        check(d['cycles']==q['cycles']and d['pools']==q['pools']<=q['rows'])
        check(d['best']==max((j for j,count in enumerate(hist)if count),default=None))
        check(set(d['negative'])==set(reader.NAMES))
        check(sum(d['negative'].values())==sum((12-j)*m for j,m in enumerate(hist)))
        check(y['gate_no']['rows']==q.get('gate_no',0)==d['negative']['MACRO_CHIEF'])
        check(q.get('gate_yes',0)+q.get('gate_no',0)==d['rows'])
        check(sum(hist[10:])==q.get('ten_plus',0)and sum(hist[7:])==q.get('seven_plus',0))
        check(d['stored_approvals']==q.get('stored_approvals',0)<=d['actual_pattern']<=min(sum(hist[10:]),d['both_veto_yes']))
        check(sum(w['rows']for w in y['by_cause'].values())==d['rows']==sum(y['quote_state'].values()))
        check(y['by_cause'].get('positive',{}).get('rows',0)==q.get('gate_yes',0))
        check(set(y['by_cause'])<=gate.CAUSES)
        check(d['history_consistent']<=d['rows']and q['repeat_reviews']==q['rows']-q['pools'])
    check(g['all']['totals'].get('other_required_yes',0)==g['mandatory_except_gate']['totals']['rows'])
    check(g['all']['totals'].get('rug_yes',0)==g['rug_yes']['totals']['rows'])
    check(g['rug_yes']['totals'].get('gate_yes',0)==v['all']['both_veto_yes'])
    check(g['mandatory_except_holder']['gate_no']['rows']==0)
    h=g['mandatory_except_gate']
    check(h['totals'].get('ten_plus',0)-h['gate_no'].get('ten_plus',0)==v['all']['actual_pattern'])
    for ns,t in g.items():
        q=t['totals']
        check(0<=q['rows']<=v['all']['rows'])
        check(set(t['by_cause'])<=gate.CAUSES)
        check(set(t['quote_state'])<=gate.DEFER|{'verified_full','quote_unavailable','unknown','other_quote_issue'})
        check(sum(t['quote_state'].values())==sum(w['rows']for w in t['by_cause'].values())==q['rows'])
        check(q.get('gate_yes',0)==t['by_cause'].get('positive',{}).get('rows',0))
        check(t['gate_no']['rows']==q.get('gate_no',0)==q['rows']-q.get('gate_yes',0))
        for row in [q,t['gate_no'],*t['by_cause'].values()]:
            check(sum(row.get('route_no_'+str(i),0)for i in range(4))==row['rows'])
            check(row.get('route_any_no',0)==row['rows']-row.get('route_no_0',0))
            check(row.get('route_same_all_three',0)<=row.get('route_no_3',0))
            check(sum(i*row.get('route_no_'+str(i),0)for i in range(4))==sum(row.get(gate.REQUIRED[r],0)for r in gate.ROUTE))
        loss=t['by_cause'].get('immediate_loss',{}).get('rows',0)
        check(sum(q.get(f,0)for f in gate.FEES)==sum(t['gate_no'].get(f,0)for f in gate.FEES)==loss)
        for reason,cause in t['by_cause'].items():
            check(sum(cause.get(f,0)for f in gate.FEES)==(loss if reason=='immediate_loss'else 0))
        check(q.get('first_pool',0)==q['pools'] if ns=='all' else q.get('first_pool',0)<=q['pools'])
        check(q.get('first_pool',0)<=q.get('first_20m',0)<=q['rows'])
        check(0<=t['gate_no'].get('route_same_all_three',0)<=t['gate_no'].get('route_no_3',0)<=t['gate_no']['rows'])
    check(v['largest_absence_seconds']<=b-a)
def compute(i,rows,issues):
    a,b=periods[i]
    v=reader.aggregate(rows,issues.copy(),a,b)
    kept=gate.select(rows,a,b)
    g=dict(all=gate.group(kept),seven=gate.group([w for w in kept if len(w['yes'])>=7]),
        mandatory_except_holder=gate.group([w for w in kept if reader.MINIMUM-{'DEV_WATCHER'}<=w['yes']]),
        mandatory_except_gate=gate.group([w for w in kept if gate.REQUIRED.keys()<=w['yes']]),
        rug_yes=gate.group([w for w in kept if 'RUG_GUARD'in w['yes']]))
    gate.verify_subset(kept,v['all'])
    gate.verify_subset([w for w in kept if len(w['yes'])>=7],v['seven'])
    gate.verify_subset([w for w in kept if reader.MINIMUM-{'DEV_WATCHER'}<=w['yes']],v['mandatory_except_holder'])
    validate(i,v,g)
    return v,g
def take(i,pin):
    design_ok(pin);guard()
    check(5<=i<14)
    a,b=periods[i];name=f'reviews-{i:02}.json'
    check(time.time()>=b+30 and not (DAY/name).exists(),'not ready')
    r=gate.visits()
    old=r.parse
    r.parse=lambda v:gate.decorate(old,v)
    rows,bad=r.source(a,b)
    v,g=compute(i,rows,bad)
    design_ok(pin);guard()
    digest=write(name,dict(period=i,pin=pin,visits=v,counts=g))
    q=v['all']
    print(i,digest,q['rows'],q['best'],q['both_veto_yes'],q['actual_pattern'],q['stored_approvals'])
def window(i,v,g):
    validate(i,v,g)
    d=v['all'];t=g['all']['totals'];causes=g['all']['by_cause']
    regular=bool(d['rows']and d['rows']==d['history_consistent']and v['largest_absence_seconds']<=180 and not
        (set(v['excluded'])-{'reference_or_other','other_roster'}))
    return dict(index=i,seconds=v['end']-v['start'],regular=regular,gap=v['largest_absence_seconds'],best=d['best'],
        totals=dict(rows=d['rows'],histories=d['history_consistent'],gate_yes=t.get('gate_yes',0),
        gate_no=d['negative']['MACRO_CHIEF'],both=d['both_veto_yes'],ten=sum(d['histogram'][10:]),
        required=d['actual_pattern'],approved=d['stored_approvals'],repeats=t['repeat_reviews'],
        first_pool=t['pools'],first_20m=t.get('first_20m',0),verified=g['all']['quote_state'].get('verified_full',0),
        route_three_no=t.get('route_no_3',0),gate_three_no=g['all']['gate_no'].get('route_no_3',0),gate_same_three=g['all']['gate_no'].get('route_same_all_three',0),
        other_ten=g['mandatory_except_gate']['gate_no'].get('ten_plus',0),other_required=g['mandatory_except_gate']['gate_no']['rows']),
        causes={k:q['rows']for k,q in causes.items()},histogram=d['histogram'],negative=d['negative'])
def total(data,start=0):
    kept=[];absent=[]
    for j,item in enumerate(data):
        i=start+j
        if item is None:absent.append(i)
        else:kept.append(window(i,*item))
    def combined(field):
        out=Counter()
        for r in kept:out.update(r[field])
        return dict(out)
    totals={k:sum(r['totals'][k]for r in kept)for k in kept[0]['totals']}if kept else None
    return dict(periods=len(data),missing=absent,recorded=len(kept),empty=sum(z['totals']['rows']==0 for z in kept),regular=sum(z['regular']for z in kept),
         observed_seconds=sum(v['seconds']for v in kept),longest_bound=max((z['gap']for z in kept),default=None),
         best=max((r['best']for r in kept if r['best']is not None),default=None),totals=totals,causes=combined('causes'),
         negative=combined('negative'),windows=kept)
def aggregate(pin,ids,record=False):
    design_ok(pin)
    check(len(ids)in(5,14))
    pairs=[]
    for i,h in enumerate(ids):
        if h=='missing':
            paths=[LAB/'visits'/f'window-{i}.json',LAB/'gate'/f'window-{i}.json']if i<5 else [DAY/f'reviews-{i:02}.json']
            check(not all(f.exists()for f in paths),'available period')
            pairs.append(None);continue
        if i<5:
            u,v=h.split('/')
            q=confirmed(LAB/'visits'/f'window-{i}.json',u)
            y=confirmed(LAB/'gate'/f'window-{i}.json',v)
            check(y['source']==u and y['method']==CLASS and y['index']==i and q['pin']==ORIGINAL)
            pairs.append((q['summary'],y['counts']))
        else:
            r=confirmed(DAY/f'reviews-{i:02}.json',h)
            check(r['pin']==pin and r['period']==i)
            pairs.append((r['visits'],r['counts']))
    body=dict(pin=pin,ids=ids,through=periods[len(ids)-1][1],complete=total(pairs),initial=total(pairs[:1]),
              underway=total(pairs[1:2],1),prior_followup=total(pairs[2:5],2),additional=total(pairs[5:],5))
    if record:
        check(time.time()>=body['through']+30)
        print('totals',len(ids),write(f'Summary-{len(ids)}.json',body))
        print(body['complete']['totals'],body['complete']['missing'])
    return body
def main(args):
    check(__debug__ and sys.version_info[:2]==(3,12))
    if args==['freeze']:
        guard()
        check(time.time()<periods[5][0]and not(DAY/'Design.json').exists())
        print(write('Design.json',dict(method=design(),utc=time.time())))
    elif args[0]=='collect'and len(args)==3:take(int(args[1]),args[2])
    elif args[0]=='report':aggregate(args[1],args[2:],True)
    else:raise ValueError()
if __name__=='__main__':main(sys.argv[1:])
