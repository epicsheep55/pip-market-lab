"""Read the frozen Pip sources and the published/viewer tables without importing the builder."""
import argparse
import ast
from collections import Counter, defaultdict
import csv
from datetime import UTC, datetime
from hashlib import sha256
from io import StringIO
import itertools
import json
import math
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ROOT = LAB.parents[1]
PUBLISH = ROOT / 'outputs/Pip-Workbench'
U = 1_000_000
CROSS = 'c49a5f5f2109ae984e6ac5604f6f2953fb7c61bcce60e94fbf7b46f4e82128d3'
FLOORS = 'deea41779082dbda89d48842481ef111225f7dd4e31f4d11c069f832ad166937'
FILES = {'Start.html','Readme.md','manrope-LICENSE.txt','Results.csv','Sales.csv',
         'Gaps.csv','Core-cases.csv','Core-events.csv'}
PERIODS = {(1,'majors'):['2026-02','2026-08'],(1,'solana'):['2026-06','2026-12'],
           (2,'majors'):['2025-02','2026-08'],(2,'solana'):['2025-07','2026-12'],
           (3,'earlier'):['2018-02','2020-01']}
TABLES = {
 'Results.csv': 'id rule first_month until_exclusive state closed_sales net_u standard_cash_u higher_cost_net_u lower_cost_net_u closed_only_u fees_u best_sale_removed_u largest_settled_drop_u hold_reference reference_net_u repeated_intervals study_screen_met'.split(),
 'Sales.csv': 'id decision_utc symbol entry_utc exit_utc reason principal_u net_u settled_cash_u'.split(),
 'Gaps.csv': 'id symbol entry_utc first_missing_utc'.split(),
}

def require(value, message):
    if not value:
        raise ValueError(message)

def equal(a,b,what):
    # Python considers False equal to 0. The viewer must retain JSON types.
    if type(a) is not type(b) or a != b:
        raise ValueError(f'{what}: expected {str(b)[:120]!r}, got {str(a)[:120]!r}')

def strict(a,b,what):
    encode = lambda x: json.dumps(x, allow_nan=False, sort_keys=True, separators=(',',':'))
    require(encode(a) == encode(b), f'{what} content, order or types differ')

def hashof(raw):
    return sha256(raw).hexdigest()

def read(p):
    require(p == p.resolve() and p.is_relative_to(ROOT) and p.is_file()
            and p.stat().st_size <= 25_000_000, 'unsafe or missing input '+p.name)
    return p.read_bytes()

def as_dict(pairs):
    out = dict(pairs)
    require(len(out) == len(pairs), 'duplicate JSON key')
    return out

def utc(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m-%d %H:%M')

def stamp(s):
    return int(datetime.strptime(s,'%Y-%m').replace(tzinfo=UTC).timestamp())

class Inputs:
    def __init__(self):
        self.digests = {}
        self.cross = self.load('crosscheck/Results.json', CROSS)
        self.core = self.load('teams/floor_view/floors.json', FLOORS)
        x = self.cross
        equal(x['scope'], 'simulation only', 'scope')
        equal(x['eligible_for_execution'], False, 'authority')
        r = self.load('run01/receipt.json', x['original']['run01/receipt.json'])
        self.first = {z['worker']:z['sha'] for z in r['records']}
        self.second = self.load('round2b/r01/results.json', x['original']['round2b/r01/results.json'])['outcome']
        r = self.load('fresh2/trial01/Receipt.json',x['supplement']['receipt'])
        self.third = {z['arm']:z['hash'] for z in r['workers']}
        d = self.load('teams/duration/results.json', x['original']['teams/duration/results.json'])
        ledgers = self.load('teams/duration/ledgers.csv', d['digests']['ledgers.csv'])
        self.long = [z for z in csv.DictReader(StringIO(ledgers)) if z['universe']=='all' and z['scenario']=='standard']
        equal(d['rules']['all']['standard']['nonoverlap_history_through_exit'], 55, 'long history periods')

    def load(self,name,digest):
        raw=read(LAB/name)
        equal(hashof(raw),digest,'frozen input '+name)
        self.digests[name]=digest
        return json.loads(raw,object_pairs_hook=as_dict) if name.endswith('.json') else raw.decode('utf-8-sig')

    def primary(self,row):
        o,site,i = row['observation'],row['site'],row['id']
        if o==1:
            book = self.load(f'run01/arm-{i:02}.json',self.first[i])['books'][site]
            values = {a['scenario']:a for a in book['outcomes'] if a['phase']=='later'}
            z = values['standard']
            equal((z['bps'],z['fee']), (20,3100),'round one fee model')
            gap = z['unresolved']
            fees = sum(math.floor(t[5]*t[6])-t[5]-t[7] for t in z['trades'])
            ledger = [t[:6]+t[7:9] for t in z['trades']]
        elif o==2:
            values = {a['scenario']:a for a in self.second[site]['portfolios']
                      if a['division']=='no_split' and a['policy']==i}
            z=values['standard']
            gap=z['first_gap']
            fees=sum(t[10] for t in z['trades'])
            ledger=[t[:5]+t[6:9] for t in z['trades']]
        else:
            book=self.load(f'fresh2/trial01/rule-{i:02}.json',self.third[i])
            values={a['cost']:a for a in book['all'] if a['delay']==1}
            z=values['standard']
            gap=z['gap']
            fees=sum(t[8] for t in z['sales'])
            ledger=[t[:8] for t in z['sales']]
        strict([values[k]['net'] for k in ('standard','stress','lower')],
               [row[k] for k in ('primary','stress','lower')], 'cost variants')
        strict(gap,row['gap'],'first unresolved price')
        equal(fees,row['cost'],'costs on closed sales')
        return ledger

def key(a):
    return f"{a['observation']}-{a['site']}-{a['id']}"

def ticket(cash):
    return min(620000,(min(820000,cash//10)-6200)//10000*10000)

def check_ledger(v,ledger,sales,gaps,hours):
    k=key(v)
    o=v['observation']
    equal(v['period'],PERIODS[o,v['site']],k+' date bounds')
    lo,hi=map(stamp,v['period'])
    cash=high=8*U
    draw=0
    prev=lo-1
    equal(len(ledger),v['sales'],k+' sale count')
    for t,s,enter,exit_,why,size,pnl,total in ledger:
        require(prev<t<enter<=exit_<hi and t%21600==0 and enter-t==3600 and exit_%3600==0,k+' chronology')
        require(why in ('time','stop') and (why=='stop' or (exit_-enter)//3600 in (12,24,48,96)),k+' hold')
        if o==2:
            equal(utc(t)[:7],utc(exit_)[:7],k+' monthly boundary')
        equal(size,ticket(cash),k+' stake')
        require(size>=420000,k+' minimum')
        cash+=pnl
        equal(total,cash,k+' settled balance')
        high=max(cash,high)
        draw=max(draw,high-cash)
        sales.append([k,utc(t),s,utc(enter),utc(exit_),why,size,pnl,total])
        prev=exit_
    equal(draw,v['draw'],k+' drawdown')
    equal(cash-8*U,v['closed'],k+' closed net')
    equal(v['passed_protocol'],all(v['protocol'].values()),k+' protocol')
    require(not v['passed_protocol'],k+' false clearance')
    if o==3:
        equal(v['reference'],None,k+' BTC reference')
    if v['gap'] is not None:
        g=v['gap']
        for name in ('primary','omit','stress','lower'):
            equal(v[name],None,k+' missing '+name)
        equal(v['mark'],'unpriced',k+' unknown')
        sym=g['asset' if o==1 else 'symbol']
        entry,miss=g['entry'],g['unknown']
        require(prev<entry-3600<entry<=miss<hi and miss%3600==0,k+' gap order')
        equal(g[('size','ticket','amount')[o-1]],ticket(cash),k+' unsettled amount')
        gaps.append([k,sym,utc(entry),utc(miss)])
        hours[miss].append([sym,k])
    else:
        equal(cash-8*U,v['primary'],k+' final net')
        equal(v['mark'],'idle' if not ledger else ('gain' if cash>8*U else 'loss'),k+' priced outcome')
        best=max([0]+[t[6] for t in ledger])
        equal(cash-8*U-best,v['omit'],k+' omission')

def historical(inputs,model,report):
    src=inputs.cross
    xs=src['series']
    equal(len(xs),54,'comparison population')
    equal(len(model['rows']),54,'embedded account count')
    for source,embedded in [('earlier','earlier'),('stress','curve'),('extended','extended')]:
        strict(model[embedded],src[source],embedded)
    sales,gaps,results=[],[],[]
    hours=defaultdict(list)
    places=Counter()
    books={}
    for a,b in zip(xs,model['rows'],strict=True):
        k=key(a)
        equal(b['key'],k,'account key')
        strict({x:y for x,y in b.items() if x not in ('key','ledger','repeated')},a,k+' account fields')
        ledger=inputs.primary(a)
        strict(b['ledger'],ledger,k+' chart')
        check_ledger(a,ledger,sales,gaps,hours)
        books[k]=[tuple(t[1:4]) for t in ledger]
        places.update(books[k])
    equal(len(books),54,'unique account ids')
    for a,b in zip(xs,model['rows'],strict=True):
        k=key(a)
        repeated=sum(places[t]>1 for t in books[k])
        equal(b['repeated'],repeated,k+' repeated intervals')
        net=a['primary']
        results.append([k,a['caption'],*a['period'],a['mark'],a['sales'],net,None if net is None else net+8*U,
                        a['stress'],a['lower'],a['closed'],a['cost'],a['omit'],a['draw'],
                        'BTC' if a['observation']==3 else 'SOL',a['reference'],repeated,False])
    winners=[key(a) for a in xs if a['mark']=='gain']
    equal(winners,['1-majors-10','2-majors-fixed'],'winners')
    x,y=(set(books[k]) for k in winners)
    z={(r['symbol'],int(r['entry']),int(r['exit'])) for r in inputs.long}
    equal((len(x),len(y),len(z),len(x&y),len(x&z),len(y&z),len(x&y&z)),(36,109,154,16,36,64,16),'overlap')
    stages=[len(xs)]
    rem=xs
    for fn in [lambda a:a['primary'] is not None, lambda a:a['sales']>0,lambda a:a['sales']>=100,
               lambda a:a['primary']>0,lambda a:a['stress'] is not None and a['stress']>0]:
        rem=[a for a in rem if fn(a)]
        stages.append(len(rem))
    equal(stages,[54,35,30,9,1,0],'decision progression')
    overlap=dict(intervals=len(places),sales=len(sales),shared=sum(v>1 for v in places.values()),
                 gaps=[[h,hours[h]] for h in sorted(hours)],winners_overlap=len(x&y),complete_hundred=stages[3])
    strict(model['overlap'],overlap,'repeated intervals and missing-price groups')
    equal((len(sales),len(places),len(gaps),len(hours)),(3128,2637,19,11),'intervals and missing prices')
    best=max((r[7],r[2]) for r in sales if r[0]==winners[1])
    equal(best,(711066,'ZECUSDT'),'best sale')
    equal(model['curve'][11:13],[2632,-4184],'adverse-price threshold')
    report['history'] = dict(states=dict(Counter(a['mark'] for a in xs)),funnel=stages,
                             sale_records=len(sales),distinct_intervals=len(places),shared_intervals=overlap['shared'],
                             unpriced=len(gaps),unpriced_hours=len(hours),market_hours=len({(r[1],r[3]) for r in gaps}),
                             blank_btc_holds=sum(a['reference'] is None for a in xs),
                             periods={f'{a}-{b}':c for (a,b),c in PERIODS.items()},overlap=[16,36,64],
                             protocols_passed=sum(a['passed_protocol'] for a in xs),
                             chart_points=len(sales)+sum(a['sales']>0 for a in xs))
    return {'Sales.csv':sales,'Gaps.csv':gaps,'Results.csv':results}


def core_replay(case,events,moves):
    # Price starts at $100. One 1e-8 unit then costs one microdollar.
    ident=case['case']
    high=cash=case['milestone']
    flexible=case['order_cap']=='relaxed'
    pct=case['floor_pct']
    stake={100*U:50*U,1000*U:100*U}[high]
    locked=(high-stake)*pct//100
    basis=high-stake-locked
    equal((case['initial_growth'],case['initial_floor'],case['risk_basis']),(stake,locked,basis),ident+' budget')
    bps,fixed=(20,0) if case['costs']=='base' else (50,50000)
    charge=lambda gross: fixed+(gross*bps+9999)//10000
    smallest=(5000000*100+84)//85
    min_budget=smallest+charge(smallest)
    equal(min_budget,5894118 if case['costs']=='base' else 5961765,ident+' minimum')
    money=lost=paid=peak=seeds=sales=blocked=draw=peak_credit=0
    min_margin=basis
    count=0
    for step,change in enumerate([case['shock_pct']]+moves[case['path']]):
        day=step*28
        start_lock=locked
        opening=cash
        budget=min(basis,opening-stake-locked)
        if not flexible:
            budget=min(budget,opening//10,820000)
        units=(budget-fixed)*10000//(10000+bps) if budget>=min_budget else 0
        buy_fee=charge(units) if units else 0
        debit=units+buy_fee
        gross=units*(100+change)//100 if units else None
        sold=bool(units and gross>=5*U)
        unsold=bool(units and not sold)
        sale_fee=charge(gross) if sold else 0
        proceeds=gross-sale_fee if sold else None
        net=proceeds-debit if sold else 0
        mark=gross-charge(gross) if unsold else 0
        invested=opening-stake-debit
        cash=invested+(proceeds if sold else 0)
        total=cash+mark
        high=max(high,cash)
        locked=((high-(50*U+(high-100*U)//18))*pct+99)//100
        money+=net
        paid+=buy_fee+sale_fee
        sales+=sold
        blocked+=int(not units and basis>0)
        peak=max(peak,money)
        draw=max(draw,high-total)
        min_margin=min(min_margin,invested-start_lock,cash-locked)
        if stake:
            failed=day
            at_failure=money
            ceiling_at_failure=peak
            lock_at_failure=locked
            lost+=stake
        credit=max(0,min(cash-locked-basis,money-ceiling_at_failure-(locked-lock_at_failure))) if not unsold else 0
        peak_credit=max(peak_credit,credit)
        limit=min(8*U,credit//2)
        halt=total*10<=high*7
        gate=('sale_unresolved' if unsold else 'permanent_halt' if halt else 'wait' if day-failed<28
              else 'no_new_profit' if not credit else 'original_cap' if not flexible
              else 'too_small' if limit<min_budget else 'fundable')
        reserve=limit if case['mode']=='repeat' and step<8 and gate=='fundable' else 0
        seeds+=bool(reserve)
        expected=dict(step=step,day=day,change_pct=change,before=opening,growth_lost=stake,
            market_budget=budget,debit=debit,units_e8=units,buy_fee=buy_fee,gross=gross,
            sell_fee=sale_fee,proceeds=proceeds,realized_change=net,cumulative_income=money,
            income_peak=peak,last_failure_day=failed,failure_income=at_failure,failure_peak=ceiling_at_failure,
            increased_lock=locked-start_lock,high=high,locked=locked,cash_before_seed=cash,unpaid_mark=mark,
            unused_core_above_basis=max(0,cash-reserve-locked-basis),fresh_before_seed=credit,gate=gate,
            funding_ceiling=limit,conditional_seed=reserve,remaining_core_cash=cash-reserve,permanent_halt=halt,
            floor_before=start_lock,cash_during_investment=invested,combined_exposure=stake+debit,
            escrow_after=reserve,cash_above_floor=cash-reserve-locked,marked_total=total,
            open_debit=debit if unsold else 0,conditional_count=seeds,approved_count=0)
        strict(events[step],expected,f'{ident} step {step}')
        require(invested>=start_lock and cash-reserve>=locked>=start_lock,ident+' floor')
        require(flexible or (debit==reserve==0),ident+' cap')
        require(not stake or not credit,ident+' post-loss income')
        require(not unsold or (halt and proceeds is None and not credit),ident+' unpriced lot')
        equal(locked+expected['cash_above_floor']+reserve+mark,total,ident+' stacked bars')
        count+=1
        stake=reserve
        if halt or unsold:
            break
    equal(count,len(events),ident+' event count')
    require(stake==0,ident+' open reservation')
    ending=dict(ending_cash=cash,ending_floor=locked,unsettled_mark=mark,total_mark=total,
                peak=high,largest_drop=draw,extra_growth_lost=lost-case['initial_growth'],
                peak_credit=peak_credit,final_credit=credit,final_gate=gate,conditional_seeds=seeds,
                actual_approved=0,market_sales=sales,blocked_buys=blocked,market_fees=paid,
                realized_market_net=money,min_cash_above_floor=min_margin,frozen=halt,
                status='sale_unresolved' if unsold else 'permanent_halt' if halt else 'complete',
                all_cash_control=case['milestone']-case['initial_growth'])
    strict({k:case[k] for k in ending},ending,ident+' totals')

def synthetic(inputs,model,report):
    f=inputs.core
    baseline={k:v for k,v in f.items() if k not in {'sources_at_design','lead','reviewer','thresholds','source_sha256'}}
    strict(model['floors'],baseline,'all embedded Core fields')
    equal(f['money_scale'],U,'Core USD scale')
    equal(f['quantity_scale'],100_000_000,'Core quantities')
    cols,fields=f['case_columns'],f['event_columns']
    TABLES['Core-cases.csv']=cols
    TABLES['Core-events.csv']=['case']+fields
    moves={'early':[-35]+[25]*7,'late':[25]*7+[-35],'flat':[0]*8,'gain':[10]*8}
    strict(f['moves'],moves,'path description')
    grid=set('/'.join(map(str,v)) for v in itertools.product([100,1000],[80,90,100],[-50,-30,0,20],
                          moves,['base','stress'],['repeat','no_draw'],['original','relaxed']))
    cases=f['cases']
    equal(len(cases),768,'case count')
    equal({c[0] for c in cases},grid,'case coverage')
    traces=[]
    gates=Counter()
    statuses=Counter()
    seeds=used=frozen=unresolved=not_bought=0
    for row,points in zip(cases,f['events'],strict=True):
        case=dict(zip(cols,row,strict=True))
        equal(row[0],'/'.join(map(str,[row[1]//U]+row[2:8])),'case id')
        events=[dict(zip(fields,p,strict=True)) for p in points]
        core_replay(case,events,moves)
        gates.update(e['gate'] for e in events)
        statuses[case['status']]+=1
        seeds+=case['conditional_seeds']
        used+=case['conditional_seeds']>0
        frozen+=case['frozen']
        unresolved+=sum(e['proceeds'] is None and e['debit']>0 for e in events)
        not_bought+=sum(e['debit']==0 for e in events)
        traces.extend([row[0],*p] for p in points)
    equal((seeds,used,unresolved,frozen,len(traces)),(94,43,16,384,3840),'Core totals')
    strict(dict(gates),f['totals']['gates'],'funding outcomes')
    strict(dict(statuses),f['totals']['statuses'],'terminal states')
    report['core']=dict(cases=len(cases),events=len(traces),synthetic_paths=16,
                        cell_count=len(cols)*len(cases)+len(fields)*len(traces),
                        conditional_stakes=seeds,seeded_cases=used,original_cap_cases=384,
                        halted=frozen,unresolved_sales=unresolved,no_purchase=not_bought,
                        cash_sales=len(traces)-unresolved-not_bought,gates=dict(gates),statuses=dict(statuses),
                        approvals=0,market_observations=0)
    return {'Core-cases.csv':cases,'Core-events.csv':traces}

def table(file,rows,raw):
    reader=csv.reader(StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    equal(next(reader),TABLES[file],file+' columns')
    nulls=0
    for i,(actual,reference) in enumerate(zip(reader,rows,strict=True),2):
        expected=['' if x is None else str(x) for x in reference]
        equal(actual,expected,file+' line '+str(i))
        nulls+=actual.count('')
    return dict(records=len(rows),cells=len(rows)*len(TABLES[file]),blanks=nulls)


CATALOGUE=[
 'PLAN.md','TASKS.md','RESUME.md','TASKS-COMPLETE.md','WORKFLOW.md','Pip Knowledge/Home.md',
 'outputs/Pip-Lab/Lab.html','outputs/Pip-Choices/Research.html','outputs/Pip-Leap/Desk/Today.html',
 'outputs/Pip-Leap/Balance/Balance.html',
 *['work/pip-lab-v1/'+x for x in ('teams/review_reasons/README.md','teams/low_turnover/README.md',
    'teams/evidence_referee/README.md','fresh2/Decision.md','teams/fresh_review/post/README.md',
    'teams/cost_boundary/Review.md','teams/floor_view/review/Review.md','teams/core_constraints/README.md')],
 *['outputs/Pip-Workbench/'+x for x in ('Results.csv','Sales.csv','Gaps.csv','Core-cases.csv','Core-events.csv','Readme.md')]
]

def link(raw,html):
    q=urlsplit(raw)
    path=unquote(q.path)
    require(not (q.scheme or q.netloc or q.query or path.startswith('/') or '\\' in path or ':' in path),'non-local route')
    # Resolve against the final project location even when the on-disk copy is staged.
    base=PUBLISH
    for part in path.split('/') if path else ['Start.html']:
        require(part and part!='.', 'empty route segment')
        base=base.parent if part=='..' else base/part
        require(base.is_relative_to(ROOT),'route escaped project')
    require(base==base.resolve(),'indirect route')
    if base.parent==PUBLISH:
        require(base.name in FILES|{'SHA256SUMS'},'unknown local route')
    else:
        require(base.is_file(),'missing route '+raw)
    target=base.relative_to(ROOT).as_posix()
    if q.fragment:
        if base==PUBLISH/'Start.html':
            body=html.split('<script')[0]
        else:
            require(target=='outputs/Pip-Lab/Lab.html','unexpected external fragment')
            body=read(base).decode('utf-8-sig').split('<script')[0]
        require(unquote(q.fragment) in re.findall(r'\sid="([^"]+)"',body),'bad fragment '+q.fragment)
        target+='#'+unquote(q.fragment)
    return target

def navigation(html,note,model):
    direct=[s for s in re.findall(r'href="([^"]+)"',html) if s!='${url}']
    catalog=[r[0] for _,group in model['routes'] for r in group]
    md=re.findall(r'\]\(([^)]+)\)',note)
    notebook=[link(s,html) for s in catalog]
    equal(notebook,CATALOGUE,'notebook destinations and ordering')
    others=[link(s,html) for s in direct+md]
    require({'#results','#reserve','#notebook','#main','Results.csv','Core-events.csv','Sales.csv',
             '../Pip-Lab/Lab.html#endurance','../Pip-Lab/Lab.html#reserve'}<=set(direct),'missing direct link')
    require({'Start.html','Results.csv','Gaps.csv','Sales.csv','Core-cases.csv','Core-events.csv','SHA256SUMS'}<=set(md),'missing methods link')
    return dict(viewer=len(direct),notebook=len(catalog),methods=len(md),unique_targets=len(set(notebook+others)),
                relative_to='outputs/Pip-Workbench',targets=sorted(set(notebook+others)))

def display(html,note,model):
    # Static source checks deliberately cover the published copy, not the templates.
    tests=[
      ('offline page',["default-src 'none'","connect-src 'none'","form-action 'none'","base-uri 'none'"]),
      ('month coverage',['18 broad-market months','17 Solana-linked months']),
      ('dated UTC displays',["timeZone:'UTC'","new Date(t*1000).toISOString()","month(v.period[1],true)","m-1-(end?1:0)"]),
      ('settled balance chart',['arr=[START,...t.map(r=>r[7])]','Completed sales','when(p[3])','delta(p[6],4)','No completed sale history','The chart stops before that position.']),
      ('unpriced histories',["if(x==null)return 'Unknown'","v.primary===null?'Unknown':money(START+v.primary)","v.primary===null?'Price gap'",'135 hourly prices']),
      ('benchmark principal',['Net on one 62¢ hold of','const ref=v.reference']),
      ('standard and stress fees',['0.20% plus $0.0031','0.50% plus $0.0062','0.10% plus $0.00031']),
      ('balance scope',['54 results','16 trades','64 of 109','55 information periods','$0.711066','$0.633254','$1.008198']),
      ('one-hour stress curve',['0.11% worse (+$0.002632)','0.12% worse','−$0.004184','v=model.curve[n]']),
      ('decision screens',['rem=rem.filter(test)','r.primary!==null','r.sales>=100','r.stress>0','Zero qualified.']),
      ('synthetic totals and gates',['16 paths','None of the 768 examples approved a restart.','money(s.ending_cash)','[r.locked,r.cash_above_floor,r.escrow_after,r.unpaid_mark||0]','money(r.marked_total)','r.proceeds','r.conditional_seed','r.gate','r.fresh_before_seed']),
      ('Core eligibility buffer',['15% sale buffer','$5.894118','$5.961765']),
      ('Core cash labels',['initial budget outside the floor','Cash including the floor while invested']),
      ('unsold stop',['The 30% drawdown stop also applies.']),
      ('null proceeds and precise amounts',["value===null?'—':money(value,false,n)","show([...basic,...extras],6)"]),
      ('Core presets and indexing',['[100,90,80].map(caseFor)',"floorIndex.get([m,pct,s,b,c,r,f].join('/'))",'floor.events[index]'])
    ]
    issues=[] if re.search(r'768 (?:scenarios across|cases,) 16 paths',html) else ['synthetic paths']
    for label,parts in tests:
        body=note if label=='month coverage' else html
        if any(q not in body for q in parts):
            issues.append(label)
    require(not re.search(r'<(?:script|frame|iframe|img|link)\b[^>]*\s(?:href|src)=',html,re.I),'external resource')
    specs=ast.literal_eval(re.search(r'const specs=(.*?)\nconst presets',html,re.S).group(1))
    equal([s[0] for s in specs],['high','shock','path','fees','reseed','cap'],'Core control names')
    options=[[str(v) for v,_ in opts] for _,_,opts in specs]
    grid={'/'.join([m,pct,shock,path,cost,mode,cap]) for m,shock,path,cost,mode,cap in itertools.product(*options)
          for pct in ('80','90','100')}
    equal(grid,{s[0] for s in model['floors']['cases']},'selectable examples')
    params=re.search(r'const presets=\{(.*?)\n\}',html,re.S).group(1)
    presets={k:ast.literal_eval(v) for k,v in re.findall(r'(\w+):(\[[^]]+\])',params)}
    equal({k:'/'.join([v[0],'80',*v[1:]]) for k,v in presets.items()},
          {'current':'1000/80/-50/gain/base/repeat/original','shock':'1000/80/-50/gain/base/repeat/relaxed',
           'good':'1000/80/0/gain/base/repeat/relaxed','gap':'100/80/-50/gain/base/repeat/relaxed'},'presets')
    return dict(checks=len(tests),selector_grid=len(grid),presets=len(presets),issues=issues)

def inventory(folder):
    require(folder==PUBLISH or folder.parent==LAB/'workbench' and re.fullmatch(r'review-[a-f0-9]{10}',folder.name),'expected staged or published directory')
    require(folder.is_dir() and folder.resolve()==folder,'bad input directory')
    equal({p.name for p in folder.iterdir()},FILES|{'SHA256SUMS'},'viewer inventory')
    manifest=read(folder/'SHA256SUMS')
    lines=manifest.decode('ascii').splitlines()
    digest=hashof(manifest)
    if folder!=PUBLISH:
        equal(folder.name,'review-'+digest[:10],'staged digest')
    files={name:read(folder/name) for name in sorted(FILES)}
    hashes={k:hashof(v) for k,v in files.items()}
    equal(lines,[v+'  '+k for k,v in hashes.items()],'manifest entries')
    return files,digest,hashes

def parse(html):
    contents=re.findall(r'<script id="snapshot" type="application/json">(.*?)</script>',html,re.S)
    equal(len(contents),1,'single embedded copy')
    return json.loads(contents[0],object_pairs_hook=as_dict)

def controls(inputs,model,html,note,tables,files):
    rejected=[]
    def must_fail(label,operation):
        try:
            operation()
        except ValueError:
            rejected.append(label)
        else:
            raise ValueError('mutation was missed: '+label)
    def alter(label,x,k,value,test):
        saved=x[k]
        try:
            x[k]=value
            must_fail(label,test)
        finally:
            x[k]=saved
    history=lambda: historical(inputs,model,{})
    core=lambda: synthetic(inputs,model,{})
    labels=lambda: equal(display(html,note.replace('17 Solana-linked months','18 Solana-linked months'),model)['issues'],[],'wrong dates')
    a=model['rows'][0]
    gap=next(a for a in model['rows'] if a['gap'])
    btc=next(a for a in model['rows'] if a['observation']==3)
    alter('unpriced shown as flat',gap,'primary',0,history)
    alter('benchmark endpoint substitution',btc,'reference',btc['endpoint_ref'],history)
    alter('false study pass',a,'passed_protocol',True,history)
    alter('fee understated',a,'cost',a['cost']-1,history)
    alter('early entry',a['ledger'][0],2,a['ledger'][0][2]-3600,history)
    alter('last cash inflated',a['ledger'][-1],7,a['ledger'][-1][7]+1,history)
    alter('first unavailable hour shifted',gap['gap'],'unknown',gap['gap']['unknown']+3600,history)
    alter('false adverse threshold',model['curve'],12,1,history)
    f=model['floors']
    points=f['events']
    def field(k):
        return f['event_columns'].index(k)
    miss=next(pt for trace in points for pt in trace if pt[field('unpaid_mark')])
    seed=next(pt for trace in points for pt in trace if pt[field('conditional_seed')])
    alter('null sale paid as zero',miss,field('proceeds'),0,core)
    alter('unsold lot counted twice',miss,field('marked_total'),miss[field('marked_total')]+miss[field('open_debit')],core)
    alter('reservation approved',seed,field('approved_count'),1,core)
    alter('wrong trace pairing',points,0,points[-1],core)
    alter('boolean mapped to zero',seed,field('permanent_halt'),0,core)
    csv_name='Gaps.csv'
    must_fail('lost CSV row',lambda:table(csv_name,tables[csv_name],files[csv_name].rsplit(b'\r\n',2)[0]))
    must_fail('external route',lambda:link('https://example.invalid/',html))
    must_fail('bad anchor',lambda:link('#missing',html))
    if '17 Solana-linked months' in note:
        must_fail('wrong Solana duration',labels)
    return rejected

def check(folder):
    files,digest,hashes=inventory(folder)
    html=files['Start.html'].decode('utf-8')
    note=files['Readme.md'].decode('utf-8')
    model=parse(html)
    inputs=Inputs()
    report=dict(folder=folder.relative_to(ROOT).as_posix(),sha256sums=digest,files=hashes,
                checker_sha256=hashof(read(Path(__file__).resolve())),python=sys.version.split()[0])
    tables=historical(inputs,model,report)|synthetic(inputs,model,report)
    report['tables']={name:table(name,rows,files[name]) for name,rows in tables.items()}
    report['navigation']=navigation(html,note,model)
    report['display']=display(html,note,model)
    report['rejected_mutations']=controls(inputs,model,html,note,tables,files)
    report['inputs']=inputs.digests
    report['outcome']='label corrections required' if report['display']['issues'] else 'pass'
    report['scope']='Offline source and export audit. Static browser code checks only. No live account, orders, new prices or signal inference.'
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--save',help='New JSON filename inside the audit folder')
    args=parser.parse_args()
    require(sys.version_info[:2]==(3,12),'requires Python 3.12')
    folder=args.folder.absolute()
    report=check(folder)
    if args.save:
        require(re.fullmatch(r'[A-Za-z0-9_-]+\.json',args.save),'receipt filename')
        where=HERE/args.save
        encoded=(json.dumps(report,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
        if where.exists():
            equal(read(where),encoded,'existing receipt')
        else:
            with where.open('xb') as out:
                out.write(encoded)
        print(args.save,hashof(encoded))
    print(report['outcome'],report['sha256sums'],report['display'],len(report['rejected_mutations']),'mutations rejected')
    return int(report['outcome']!='pass')

if __name__=='__main__':
    sys.exit(main())

