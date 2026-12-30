"""PIP-39. No imports from any scoring program. Read sealed events, price them and test every reported assertion."""
import collections, csv, datetime as dt, hashlib, json, math, struct, sys
from decimal import Decimal
from pathlib import Path
from functools import lru_cache

HOME = Path(__file__).resolve().parent
BASE = HOME.parents[1]
PINS = {
    'crosscheck/Initial.json':'e1970d281100b1445b3b6ecbf48dc16b70b41207f7a43c88604f56b3bb61e8ac',
    'crosscheck/Study3.json':'c53e55909525c0ffad704a079549705d323446a7f8f1aee4bc7c5d6a293b9d79',
    'crosscheck/Results.json':'c49a5f5f2109ae984e6ac5604f6f2953fb7c61bcce60e94fbf7b46f4e82128d3',
}
BASKETS = ('majors','solana')
SPLITS = ('no_split','immediate','delayed','marginal20','example_fit')
COSTS = {'standard':(20,3100),'stress':(50,6200),'lower':(10,310)}
ALL = COSTS | {'zero':(0,0)}
START = 8_000_000
HOLD = [0,24,12,24,12,48,12,24,24,12,96,24,24,96,24,24]
LIMITS = {'majors':['2024-08','2025-08','2026-02','2026-08'],'solana':['2025-01','2025-12','2026-06','2026-12']}
POLICIES = dict(cash='Stay in cash',fixed='Four-day hold',leader='Recent leader',positive='Positive leader',
                resilient='Resilient leader',proof='Require 100 sales',retire='Pause after a loss',exclude='Hold without ZEC')
HASHES = {}
RUN = {}
TAPES = {}
PRIMARY = collections.defaultdict(list)
COUNT = collections.Counter()
CHALLENGES = []

def need(valid,reason):
    if not valid:
        raise ValueError(reason)

def serialized(x):
    return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()

def eq(x,y,tag):
    if serialized(x)!=serialized(y):
        if type(x)==type(y)==dict and x.keys()==y.keys():
            for key in x: eq(x[key],y[key],f'{tag}/{key}')
        elif type(x)==type(y)==list and len(x)==len(y):
            for i,(p,q) in enumerate(zip(x,y)): eq(p,q,f'{tag}[{i}]')
        raise ValueError(f'{tag}: {str(x)[:175]} vs {str(y)[:175]}')

def sha(body):
    return hashlib.sha256(body).hexdigest()

def raw(name,pin=None):
    f=BASE/name
    need(f==f.resolve() and f.is_relative_to(BASE) and f.is_file(),name)
    b=f.read_bytes()
    h=sha(b)
    eq(h,HASHES.setdefault(name,h),name)
    if pin or name in PINS:
        eq(h,pin or PINS[name],name)
    return b

def obj(name,pin=None):
    def unique(pairs):
        data=dict(pairs)
        need(len(data)==len(pairs),'duplicate JSON fields')
        return data
    return json.loads(raw(name,pin),object_pairs_hook=unique)

def indexed(rows,*keys):
    out={tuple(row[k] for k in keys):row for row in rows}
    need(len(out)==len(rows),f'duplicate {keys}')
    return out

@lru_cache(None)
def ts(ym):
    return int(dt.datetime.fromisoformat(ym+'-01T00:00:00+00:00').timestamp())

@lru_cache(None)
def ym(t):
    return dt.datetime.fromtimestamp(t,dt.UTC).strftime('%Y-%m')

def calendar(a,b):
    result=[a]
    y,m=map(int,a.split('-'))
    while result[-1]!=b:
        y,m=y+(m==12),m%12+1
        result.append(f'{y}-{m:02}')
    return result

def load_tape(group,names,origin,end,blob):
    n=(end-origin)//3600
    eq(len(blob),n*56*7,'hours')
    need(len(set(names))==7,'roster')
    for j,sym in enumerate(names):
        rows=struct.iter_unpack('<7d',memoryview(blob)[j*n*56:(j+1)*n*56])
        TAPES[group,sym]={origin+3600*i:(o,lo) for i,(o,_,lo,*_) in enumerate(rows) if o>0}

def proceeds(stake,r,bp,fee):
    return int(stake*((10_000-bp)/10_000)**2*r)-stake-2*fee

@lru_cache(None)
def benchmark(group,a,b,cost,wait=1,endpoint=False):
    symbol={'majors':'SOLUSDT','solana':'SOLUSDC','earlier':'BTCUSDT'}[group]
    tape=TAPES[group,symbol]
    first,last=ts(a)+wait*3600,ts(b)-3600
    if first not in tape or last not in tape: return None
    if not endpoint and any(t not in tape for t in range(first,last,3600)): return None
    return proceeds(620000,tape[last][0]/tape[first][0],*ALL[cost])

@lru_cache(None)
def outcome(group,symbol,entry,span):
    tape=TAPES[group,symbol]
    need(entry in tape,'missing entry')
    price=tape[entry][0]
    limit=Decimal(str(price))*Decimal('.85') if group=='earlier' else price*.85
    end=entry+span*3600
    for t in range(entry,end+1,3600):
        if t not in tape:
            return t,'gap',None
        o,low=tape[t]
        if t==end:
            return t,'time',o/price
        if (Decimal(str(low)) if group=='earlier' else low)<=limit:
            return t,'stop',min(.85,o/price)

def ticket(growth,flat):
    cents=min(62,(min(820000,growth//10)-2*flat)//10000)
    return 10000*cents if cents>=42 else 0

def positive(value): return value is not None and value>0
def above(value,other): return value is not None and other is not None and value>other
def check_subset(observed,values,tag): eq({k:observed[k] for k in values},values,tag)


def ledger(kind,group,rule,a,b,cost,rows,gap=None,wait=1,division='no_split',penalty=0,choices=None):
    """Reprice given entry events. No signal optimization or inference of missing marks."""
    balance=peak=START
    previous=reserve=draw=fees=0
    bp,flat=ALL[cost]
    pnl=[]
    symbols=collections.Counter()
    dates=collections.Counter()
    skips=0
    for index,row in enumerate(rows+([None] if gap else [])):
        if row is None:
            symbol=gap.get('asset',gap.get('symbol'))
            entry=gap['entry']
            t=entry-wait*3600
            arm=choices[ym(t)] if choices else rule
        else:
            t,symbol,entry=row[:3]
            arm=row[5] if kind=='two' else rule
            if choices: eq(arm,choices[ym(t)],'prior decision')
        need(t%21600==0 and ts(a)<=t<ts(b) and t>previous and entry==t+wait*3600,'time or carryover')
        length=HOLD[arm]
        due=entry+length*3600
        need(due<ts(b),'exit outside window')
        if kind in ('two','curve'):
            need(ym(due)==ym(t),'month boundary')
        cash=ticket(balance-reserve,flat)
        need(cash>=420000 and cash+2*flat<=min((balance-reserve)//10,820000),'order cap')
        exit,reason,r=outcome(group,symbol,entry,length)
        previous=exit
        if row is None:
            need(reason=='gap','invented missing mark')
            if kind=='one': expected=dict(decision=t,asset=symbol,entry=entry,unknown=exit,size=cash)
            if kind=='two': expected=dict(symbol=symbol,month=ym(t),entry=entry,unknown=exit,ticket=cash)
            if kind=='three': expected=dict(symbol=symbol,decision=t,entry=entry,unknown=exit,amount=cash)
            if kind=='curve': expected=dict(asset=symbol,decision=t,entry=entry,gap=exit,amount=cash)
            eq(gap,expected,'unresolved holding')
            break
        need(reason!='gap','priced through a gap')
        change=proceeds(cash,r*((10000-penalty)/10000),bp,flat)
        charges=int(cash*(round(r,12) if kind=='one' else r))-cash-change
        fees+=charges
        balance+=change
        peak=max(peak,balance)
        draw=max(draw,peak-balance)
        if kind=='two':
            need(peak<16_000_000,'review post-$16 tier')
            if division=='immediate':
                reserve=peak-math.isqrt(peak*START)
        control=[t,symbol,entry,exit,reason]
        if kind in ('one','long'): control.extend([cash,round(r,12),change,balance])
        elif kind=='two': control.extend([arm,cash,change,balance,reserve,charges])
        else: control.extend([cash,change,balance,charges])
        if row!=control or any(type(v)!=type(w) for v,w in zip(row,control)):
            eq(row,control,f'{kind} event {index}')
        pnl.append(change)
        dates[ym(exit)]+=change
        symbols[symbol]+=change
    COUNT[kind+'_accounts']+=1
    COUNT[kind+'_sale_rows']+=len(rows)
    COUNT[kind+'_unknown']+=int(bool(gap))
    closed=balance-START
    eq(sum(pnl),closed,'closed')
    omit=lambda v: None if gap else closed-max([0,*v])
    return dict(n=len(pnl),closed=closed,net=None if gap else closed,cost=fees,draw=draw,gap=gap,
                wins=sum(x>0 for x in pnl),flat=pnl.count(0),peak=peak,locked=reserve,
                omit=omit(pnl),drop_month=omit(dates.values()),drop_asset=omit(symbols.values()),
                best=max(pnl,default=0),assets=dict(symbols),months=dict(dates))

def summary(study,site,arm,title,period,base,stress,lower,hold,tests,events,**kwargs):
    need(all(type(v)==bool for v in tests.values()) and tests,'invalid gates')
    passed=all(tests.values())
    need(not passed,'new historical qualification requires review')
    net,n,omit=base['net'],base['n'],base['omit']
    status='unpriced' if net is None else 'gain' if net>0 else 'loss' if net<0 else 'idle' if not n else 'flat'
    if not n and net is not None: eq(net,0,'idle cash')
    quick=dict(complete=net is not None,sales100=True if n>=100 else None if net is None else False,
               net_positive=None if net is None else net>0,stress_positive=None if stress is None else stress>0,
               benchmark=None if net is None or hold is None else net>hold,best_removed=None if omit is None else omit>0,
               published=passed)
    PRIMARY[study].extend(tuple(e[1:4]) for e in events)
    if site=='majors' and ((study==1 and arm==10) or (study==2 and arm=='fixed')):
        PRIMARY['winner'+str(study)]=[tuple(e[1:4]) for e in events]
    return dict(observation=study,site=site,id=arm,caption=title,period=period,
                decision=arm if study==2 else 'rule',limitation=['','same_name','reused','new_history'][study],
                primary=net,sales=n,stress=stress,lower=lower,reference=hold,draw=base['draw'],cost=base['cost'],
                gap=base['gap'],closed=base['closed'],omit=omit,mark=status,quick=quick,protocol=tests,
                passed_protocol=passed,**(dict(previous_net=None,previous_n=None)|kwargs))

def first():
    receipt=obj('run01/receipt.json')
    design=obj('protocol.json',receipt['plan'])['data']
    eq(design['periods'],LIMITS,'fixed periods')
    eq(design['hours'],HOLD[1:13],'holds')
    eq(design['scenarios'],[[k,*v] for k,v in COSTS.items()],'costs')
    eq(design['start'],START,'seed')
    for group,pins in design['sources'].items():
        info=obj(f'inputs/{group}.json',pins['json'])
        eq(info['sha'],pins['bin'],'tape')
        load_tape(group,info['symbols'],info['start'],info['end'],raw(f'inputs/{group}.bin',info['sha']))
    data=indexed(obj('run01/outcomes.json',receipt['digest']),'group','id','phase','scenario')
    audit=obj('teams/raceaudit/receipt.json')
    criteria=indexed(audit['filters_by_arm_and_group'],'group','id')
    eq([len(data),len(criteria),len(receipt['records'])],[216,24,12],'study 1 coverage')
    results={}
    for worker in receipt['records']:
        arm=worker['worker']
        original=obj(f'run01/arm-{arm:02}.json',worker['sha'])
        eq([original['arm'],original['plan']],[arm,receipt['plan']],'sealed arm')
        for group,book in original['books'].items():
            eq([book['duration'],book['label'],book['id']],[HOLD[arm],design['arms'][arm-1],arm],'arm definition')
            for row in book['outcomes']:
                phase,cost=row['phase'],row['scenario']
                key=(group,arm,phase,cost)
                need(key not in results,'duplicate account')
                j=['explore','validation','later'].index(phase)
                a,b=LIMITS[group][j:j+2]
                q=ledger('one',group,arm,a,b,cost,row['trades'],row['unresolved'])
                without=q['closed']-q['best'] if q['n']>1 else None
                if q['net'] is not None: q['omit']=without
                results[key]=q | dict(events=row['trades'],hold=benchmark(group,a,b,cost))
                bp,fee=COSTS[cost]
                check_subset(row,dict(group=group,id=arm,start=a,end=b,bps=bp,fee=fee,n=q['n'],flat=q['flat'],
                                 wins=q['wins'],net=q['net'],closed_net=q['closed'],draw=q['draw'],cost_total=q['cost'],
                                 hold_sol=results[key]['hold'],without_best=without),'study 1 accounting')
                eq({k:v for k,v in row.items() if k!='trades'},data[key],'study 1 worker totals')
    eq(len(results),216,'study 1 totals')
    out=[]
    for group in BASKETS:
        for arm,label in enumerate(design['arms'],1):
            prior=results[group,arm,'validation','standard']
            later=results[group,arm,'later','standard']
            risk=results[group,arm,'later','stress']['net']
            low=results[group,arm,'later','lower']['net']
            both=(prior,later)
            tests={'100_closed_each':min(q['n'] for q in both)>=100,
                   'outcomes_known':None not in (prior['net'],later['net'],risk),
                   'positive_both':all(positive(q['net']) for q in both),
                   'beats_sol_both':all(above(q['net'],q['hold']) for q in both),
                   'positive_ex_best_both':all(positive(q['omit']) for q in both),
                   'positive_stress_later':positive(risk)}
            check_subset(criteria[group,arm],dict(criteria=tests,passes=all(tests.values()),label=label,
                         later_n=later['n'],validation_n=prior['n'],later_net=later['net'],validation_net=prior['net'],
                         later_stress=risk),'study 1 gates')
            out.append(summary(1,group,arm,label,LIMITS[group][-2:],later,risk,low,later['hold'],tests,later['events'],
                               previous_net=prior['net'],previous_n=prior['n']))
    eq(COUNT['one_sale_rows'],audit['closed_ledger_rows_including_repetitions'],'row count')
    return out,receipt['plan'],design['arms']


def rankings(group,book,windows):
    """Rank exclusively from the prior six rehearsal months supplied under the worker seals."""
    dates=calendar(LIMITS[group][0],LIMITS[group][-1])
    eq(len(windows),len(dates)-7,'evaluation months')
    last=None
    for j,window in enumerate(windows,6):
        records={}
        for k in range(1,13):
            history=book[k]['history'][j-6:j]
            eq([[q['start'],q['end']] for q in history],[[dates[t],dates[t+1]] for t in range(j-6,j)],'observed window')
            ref=[m['values']['standard'] for m in history]
            high=[m['values']['stress']['net'] for m in history]
            total=lambda amounts: None if None in amounts else sum(amounts)
            net=total([x['net'] for x in ref])
            records[k]=dict(net=net,latest=ref[-1]['net'],n=sum(x['n'] for x in ref),stress=total(high),
                winning=sum(positive(x['net']) for x in ref),sol=total([x['hold_sol'] for x in ref]),
                omitted=None if net is None else net-max(x['best'] for x in ref))
        sorted_ids=sorted([k for k,v in records.items() if v['net'] is not None and v['n']],key=lambda k:(-records[k]['net'],k))
        gains=[k for k in sorted_ids if positive(records[k]['net'])]
        robust=[k for k in gains if positive(records[k]['stress']) and positive(records[k]['omitted']) and records[k]['winning']>=3]
        proof=[k for k in robust if records[k]['n']>=100 and above(records[k]['net'],records[k]['sol'])]
        ignored=last if last and (records[last]['latest'] or 0)<0 else None
        first_id=lambda ids:next(iter(ids),None)
        vote=dict(cash=None,fixed=10,leader=first_id(sorted_ids),positive=first_id(gains),resilient=first_id(robust),
                  proof=first_id(proof),retire=first_id(k for k in gains if k!=ignored))
        if group=='majors': vote['exclude']=13
        last=vote['retire']
        eq(window,dict(earliest=dates[j-6],asof=dates[j],end=dates[j+1],rank={str(k):v for k,v in records.items()},
                       decision=vote,blocked=ignored),'calendar selection')
    return dates[6],dates[-1]

def second(parent):
    costref=obj('teams/cost_boundary/receipt.json')
    economics=obj('economics/Protocol.json',costref['protocol_sha'])['plan']
    rec=obj('round2b/r01/receipt.json',economics['receipt'])
    info=obj('round2b/Protocol.json',rec['protocol'])['design']
    eq([info['parent'],info['seed'],info['scenarios'],info['policy'],info['splits']],
       [parent,START,[[k,*v] for k,v in COSTS.items()],list(POLICIES),list(SPLITS)],'round 2 carryover')
    histories={g:{} for g in BASKETS}
    for worker in rec['workers']:
        k=worker['worker']
        data=obj(f'round2b/r01/arm-{k:02}.json',worker['sha'])
        eq([data['id'],data['policy']],[k,rec['protocol']],'monthly book')
        for g in BASKETS:
            for part in data['baskets'][g]:
                need(part['id'] not in histories[g] and part['group']==g,'duplicate rehearsal')
                histories[g][part['id']]=part
    study=obj('round2b/r01/results.json',rec['output'])
    eq(study['protocol'],rec['protocol'],'monthly protocol')
    evidence=obj('teams/selection_review/reconciliation.json')
    eq(evidence['source_sha256'],rec['output'],'review source')
    out=[]
    missing=collections.Counter()
    for g in BASKETS:
        result=study['outcome'][g]
        calendar_rows=result['months']
        a,b=rankings(g,histories[g],calendar_rows)
        eq(result['sol'],{name:benchmark(g,a,b,name) for name in COSTS},'SOL study 2')
        base={}
        series=indexed(result['portfolios'],'policy','scenario','division')
        policies=[p for p in POLICIES if p!='exclude' or g=='majors']
        eq(len(series),len(policies)*len(SPLITS)*len(COSTS),'monthly cases')
        for policy in policies:
            choices={v['asof']:v['decision'][policy] for v in calendar_rows}
            for c in COSTS:
                for split in SPLITS:
                    item=series[policy,c,split]
                    gap=item['first_gap']
                    events=item['trades']
                    v=ledger('two',g,None,a,b,c,events,gap,division=split,choices=choices)
                    if gap: missing[gap['symbol'],gap['unknown']]+=1
                    running=START
                    locked=0
                    reports=item['reports']
                    expected_months=[m for m in choices if not gap or m<=gap['month']]
                    eq([r['month'] for r in reports],expected_months,'no resumption')
                    for m,report in zip(expected_months,reports):
                        chunk=[e for e in events if ym(e[3])==m]
                        delta=sum(e[7] for e in chunk)
                        running+=delta
                        if chunk: locked=chunk[-1][9]
                        check_subset(report,dict(arm=choices[m],closes=len(chunk),net=None if gap and m==gap['month'] else delta,
                                                 settled=running,held=locked),'monthly ledger')
                    idle=sum(choices[m] is None for m in expected_months)
                    check_subset(item,dict(closes=v['n'],net=v['net'],closed_net=v['closed'],winners=v['wins'],draw=v['draw'],
                                locked=v['locked'],settled_high=v['peak'],cost=v['cost'],without_trade=v['omit'],
                                without_month=v['drop_month'],skip=idle,month_count=len(reports)-int(bool(gap)),
                                active=len(v['months'])),'study 2 account')
                    if split=='no_split': base[policy,c]=v|dict(events=events,idle=idle)
        for p in policies:
            q=base[p,'standard']
            n=q['net']
            high=base[p,'stress']['net']
            cheap=base[p,'lower']['net']
            sol=result['sol']['standard']
            compare={k:base[k,'standard']['net'] for k in ('fixed','leader','positive')}|dict(sol=sol,cash=0)
            delta={k:None if n is None or x is None else n-x for k,x in compare.items()}
            tests=dict(complete=n is not None and high is not None,history=q['n']>=100,beats_cash=positive(n),
                       beats_fixed=positive(delta['fixed']),beats_sol=positive(delta['sol']),omit_best=positive(q['omit']),
                       omit_month=positive(q['drop_month']),resilient=positive(high))
            eq(result['tests'][p],dict(research_only=all(tests.values()),tests=tests,vs=delta),'2 gates')
            out.append(summary(2,g,p,POLICIES[p],[a,b],q,high,cheap,sol,tests,q['events'],idle=q['idle']))
            if g=='majors' and p=='fixed':
                RUN['fixed']={k:q[k] for k in ('closed','n','cost','omit','drop_month')}
                RUN['fixed']['stress']=high
    eq(study['research_shortlist'],[],'monthly shortlist')
    eq([len(missing),sum(missing.values())],[evidence['incidents_shared_by_unresolved_accounts'],evidence['unknown_account_net']],'ORCA clusters')
    RUN['round2_missing_incidents']=[dict(symbol=s,unknown=t,paths=n) for (s,t),n in missing.items()]
    return out


def confirm_early_events(record,selected,roster):
    """Prove observed sales and skips exhaust the sealed decision stream, up to a missing held price."""
    arm=record['arm']
    start,end=map(ts,(record['start'],record['end']))
    wait=record['delay']*3600
    flat=ALL[record['cost']][1]
    totals=collections.Counter()
    busy=start-1
    equity=START
    events=iter(record['sales'])
    for t in range(start,end,21600):
        totals['checks']+=1
        j=selected[t]
        if j is None: continue
        totals['signals']+=1
        if t<=busy:
            totals['held']+=1
            continue
        entry=t+wait
        if entry+HOLD[arm]*3600>=end:
            totals['late']+=1
            continue
        if not ticket(equity,flat):
            totals['minimum']+=1
            continue
        symbol=roster[j]
        if entry not in TAPES['earlier',symbol]:
            totals['no_entry']+=1
            busy=entry
            continue
        busy,reason,_=outcome('earlier',symbol,entry,HOLD[arm])
        if reason=='gap':
            totals['unpriced']+=1
            gap=record['gap']
            eq([symbol,t],[gap['symbol'],gap['decision']],'held missing')
            break
        totals[reason]+=1
        row=next(events)
        need([t,symbol]==row[:2],'untaken selection')
        equity=row[7]
    need(next(events,None) is None,'unexplained sale')
    eq(record['audit'],dict(totals),'third counts')

def third(supplement,parent,old_labels):
    source=obj('fresh2/Prepared.json',supplement['source'])
    protocol=obj('fresh2/Protocol.json',supplement['pin'])['design']
    root='fresh2/trial01/'
    receipt=obj(root+'Receipt.json',supplement['receipt'])
    eq([source['pin'],receipt['pin'],receipt['source']],[supplement['pin']]*2+[supplement['source']],'source seal')
    eq([protocol['previous'],protocol['arms'][:12],protocol['holds'],protocol['seed'],protocol['cases']],
       [parent,old_labels,HOLD[1:],START,[[k,*v] for k,v in ALL.items()]],'inherited definitions')
    review=obj(root+'Judgment.json',receipt['results'])
    roster=protocol['roster']
    origin=ts('2018-01')
    a,b='2018-02','2020-01'
    load_tape('earlier',roster,origin,ts(b),raw('fresh2/hours.bin',source['binary']))
    dates=calendar(a,b)
    coverage={k:[0,0] for k in dates[:-1]}
    active={s:len(TAPES['earlier',s]) for s in roster}
    trailing=collections.Counter()
    grid=list(range(ts(a),ts(b),21600))
    eligibility={}
    for t in grid:
        flags=[all(h in TAPES['earlier',s] for h in range(t-168*3600,t,3600)) for s in roster]
        trailing.update(s for s,f in zip(roster,flags) if f)
        status=coverage[ym(t)]
        status[0]+=sum(flags)>=4
        status[1]+=1
        eligibility[t]=flags
    complete=sum(x for x,_ in coverage.values())
    months=sum(10*x>=7*y for x,y in coverage.values())
    passes=months>=18 and complete*10>=len(grid)*7
    check_subset(source,dict(dates=len(grid),full=complete,eligible=months,coverage_pass=passes,months=coverage,
                             rows=active,complete_history=dict(trailing)),'source coverage')
    workers=receipt['workers']
    eq([p['arm'] for p in workers],list(range(1,16)),'study 3 arm list')
    for p in workers:
        need(receipt['started']<=p['begin']<p['end']<=receipt['finished'] and p['launched'] in (p['pid'],p['parent']),'worker record')
    concurrency=max(sum(p['begin']<=t['begin']<p['end'] for p in workers) for t in workers)
    books={}
    labels=protocol['arms']
    full_sales=0
    for p in workers:
        k=p['arm']
        record=obj(root+f'rule-{k:02}.json',p['hash'])
        eq([record['arm'],record['name']],[k,labels[k-1]],'third label')
        selected={origin+3600*i:j for i,j in record['selected']}
        eq(list(selected),grid,'third grid')
        eq(len(record['selected']),len(grid),'third duplicate grid')
        for t,j in selected.items():
            if j is not None:
                flags=eligibility[t]
                need(0<=j<7 and flags[j] and sum(flags)>=4,'ineligible selection')
        full=indexed(record['all'],'cost','delay')
        yrs=indexed(record['years'],'start','end')
        monthly=indexed(record['monthly'],'start','end','cost')
        eq([len(full),len(yrs),len(monthly)],[8,2,46],'third scenario totals')
        def verify(r,period,lo,hi,cost,wait):
            check_subset(r,dict(arm=k,period=period,start=lo,end=hi,cost=cost,delay=wait),'third scope')
            confirm_early_events(r,selected,roster)
            v=ledger('three','earlier',k,lo,hi,cost,r['sales'],r['gap'],wait)
            hold=benchmark('earlier',lo,hi,cost,wait)
            endpoints=benchmark('earlier',lo,hi,cost,wait,True)
            check_subset(r,dict(n=v['n'],wins=v['wins'],net=v['net'],closed=v['closed'],fees=v['cost'],draw=v['draw'],
                          without_sale=v['omit'],without_asset=v['drop_asset'],without_month=v['drop_month'],
                          assets=v['assets'],months=v['months'],btc=hold,btc_endpoints=endpoints),'third account')
            return v|dict(btc=hold,endpoint=endpoints,events=r['sales'])
        continuous={(c,d):verify(full[c,d],'all',a,b,c,d) for c in ALL for d in (1,2)}
        full_sales+=sum(v['n'] for v in continuous.values())
        annual=[verify(yrs[x,y],'year',x,y,'standard',1)['net'] for x,y in [(a,'2019-01'),('2019-01',b)]]
        resets=[verify(monthly[x,y,c],'month',x,y,c,1) for c in ('standard','stress') for x,y in zip(dates,dates[1:])]
        books[k]=(continuous,annual,sum(v['net'] is not None for v in resets[:23]))
    check_subset(review,dict(coverage=passes,overlap=concurrency,full_sales=full_sales,all_rows=COUNT['three_sale_rows'],
                             tested=COUNT['three_accounts']),'study 3 totals')
    gates=indexed(review['gate'],'arm')
    out=[]
    for k,(combined,years,count) in books.items():
        x=combined['standard',1]
        y=combined['standard',2]
        stress=combined['stress',1]['net']
        lower=combined['lower',1]['net']
        zero=combined['zero',1]['net']
        tests=dict(coverage=passes,closed=x['n']>=100 and x['net'] is not None,both_years=all(map(positive,years)),
                   cost_and_delay=all(positive(combined[c,d]['net']) for c in ('standard','stress') for d in (1,2)),
                   resilient=all(positive(x[key]) for key in ('omit','drop_month','drop_asset')),
                   above_btc=all(above(v['net'],v['btc']) for v in (x,y)),
                   above_reference_if_primary=k!=13 or all(above(combined['standard',d]['net'],books[10][0]['standard',d]['net']) for d in (1,2)))
        eq(gates[k,],dict(arm=k,tests=tests,research_only=all(tests.values()),net=x['net'],n=x['n'],higher=stress,
                          lower=lower,no_cost=zero,later_entry=y['net'],years=years,without_symbol=x['drop_asset'],
                          btc=x['btc'],gap=x['gap'],first_issue=next((t for t,v in tests.items() if not v),None),
                          complete_months=count),'third gate')
        out.append(summary(3,'earlier',k,labels[k-1],[a,b],x,stress,lower,x['btc'],tests,x['events'],
                        year=years,without_asset=x['drop_asset'],endpoint_ref=x['endpoint'],later_entry=y['net'],
                        monthly_completed=count,zero=zero))
    return out,dict(usable=complete,total=len(grid),months=months,ok=passes,active=active,peak=concurrency,windows=COUNT['three_accounts'])


def extended_and_curve():
    source=obj('teams/duration/results.json')
    eq(source['seal'],source['digests']['protocol.json'],'long seal')
    plan=obj('teams/duration/protocol.json',source['seal'])['frozen']['round1']
    eq(plan['protocol.json'],HASHES['protocol.json'],'history reused')
    tables=collections.defaultdict(list)
    lines=raw('teams/duration/ledgers.csv',source['digests']['ledgers.csv']).decode().splitlines()
    for row in csv.reader(lines[1:]):
        group,c,t,s,entry,exit,reason,cash,ratio,pnl,settled=row
        if c in COSTS:
            tables[group,c].append([int(t),s,int(entry),int(exit),reason,int(cash),float(ratio),int(pnl),int(settled)])
    eq(len(tables),6,'main two-year cells')
    extended={'all':{},'omit_ZEC':{}}
    for (name,c),events in tables.items():
        ref=source['rules'][name][c]
        if name=='omit_ZEC': need(all(e[1]!='ZECUSDT' for e in events),'no-ZEC replay')
        v=ledger('long','majors',10,'2024-08','2026-08',c,events)
        sol=benchmark('majors','2024-08','2026-08',c)
        eq(source['reference'][c]['SOL_net'],sol,'two-year SOL')
        check_subset(ref,dict(net=v['net'],ending=START+v['net'],closed_positions=v['n'],ledger_sha256=sha(serialized(events)),
                         without_best=v['omit'],excess_over_SOL=v['net']-sol,winners=v['wins']),'extension')
        eq([ref['max_drawdown']['absolute'],ref['asset']['all'],ref['month']['all']],
           [v['draw'],v['assets'],v['months']],'extension details')
        extended[name][c]=[v['net'],v['n']]
        if name=='all' and c=='standard':
            PRIMARY['long']=[tuple(e[1:4]) for e in events]
            RUN['duration']=dict(zec=v['assets']['ZECUSDT'],other_positions=v['net']-v['assets']['ZECUSDT'],
                                 no_replacement_best_sale=v['omit'],sol=sol)
    review=obj('teams/cost_boundary/receipt.json')
    inputs=obj('economics/Protocol.json',review['protocol_sha'])['plan']
    field=obj('field/0.json',inputs['snapshot'])
    price=obj('economics/Cases.json',review['cases_sha'])
    floors=indexed(price['floors'],'symbol')
    symbols=sorted(sym for group,sym in TAPES if group in BASKETS)
    eq(sorted(k[0] for k in floors),symbols,'snapshot universe')
    amounts=collections.Counter()
    for (s,),item in floors.items():
        amount=Decimal(field['min'][s])
        amounts[str(amount.normalize())]+=1
        eq([Decimal(item['floor'])==amount,item['principal_possible'],item['within_total_cap']],
           [True,amount<=Decimal('.62'),amount<=Decimal('.80')],'snapshot minimum')
    need(all(Decimal(value)>Decimal('.80') for value in amounts),'unexpected eligible size')
    RUN['frozen_minimums']=dict(amounts)
    curves=indexed(price['histories'],'group','mode','delay')
    eq(len(curves),9,'curve count')
    published=[]
    for group,mode in [('majors','fixed'),('majors','exclude'),('solana','fixed')]:
        a=calendar(LIMITS[group][0],LIMITS[group][-1])[6]
        b=LIMITS[group][-1]
        for delay in (1,2,7):
            block=curves[group,mode,delay]
            cases=block['cases']
            eq(len(cases),24,'curve levels')
            values=[]
            for i,case in enumerate(cases):
                tag='standard' if i<21 else ['stress','lower','zero'][i-21]
                bp,flat=ALL[tag]
                penalty=i if i<21 else 0
                entries=case['rows']
                if mode=='exclude': need(all(r[1]!='ZECUSDT' for r in entries),'ZEC leak')
                v=ledger('curve',group,10,a,b,tag,entries,case['missing'],wait=delay,penalty=penalty)
                check_subset(case,dict(fees=tag,bp=bp,flat=flat,adverse=penalty,delay=delay,n=v['n'],net=v['net'],
                             partial=v['closed'],costs=v['cost']),'repriced history')
                if i<21: values.append(v['net'])
            check_subset(block,dict(first_loss=next((i for i,x in enumerate(values) if x is not None and x<0),None),
                         last_gain=max((i for i,x in enumerate(values) if positive(x)),default=None)),'curve sign')
            if (group,mode,delay)==('majors','fixed',1):
                published=values
                eq(PRIMARY['winner2'],[tuple(e[1:4]) for e in cases[0]['rows']],'same 109 sales')
                eq(values[0],RUN['fixed']['closed'],'reference curve')
                RUN['fixed'].update(first_loss_bp=block['first_loss'],net_11bp=values[11],net_12bp=values[12])
    eq([COUNT['curve_accounts'],COUNT['curve_sale_rows']],[review['matched_cases'],review['matched_rows']],'repricing totals')
    return extended,published


def scope_and_reuse(rows):
    groups=collections.defaultdict(list)
    for v in rows:
        gap=v['gap']
        if gap:
            key=gap['unknown'],gap.get('symbol',gap.get('asset'))
            groups[key].append(dict(study=v['observation'],site=v['site'],id=v['id'],entry=gap['entry']))
    RUN['missing_price_clusters']=[dict(when=dt.datetime.fromtimestamp(t,dt.UTC).isoformat(),symbol=s,affected=items)
                         for (t,s),items in sorted(groups.items())]
    RUN['gap_counts']=dict(account_rows=sum(len(r) for r in groups.values()),
                           hours=len({t for t,s in groups}),symbol_hours=len(groups),
                           symbol_entry_gap=sum(len(set(r['entry'] for r in rec)) for rec in groups.values()))
    def unique(events):
        return dict(sale_rows=len(events),distinct_symbol_entry=len({e[:2] for e in events}),distinct_symbol_entry_exit=len(set(events)))
    RUN['exposure']={str(k):unique(PRIMARY[k]) for k in [1,2,3]}
    RUN['exposure']['combined']=unique(PRIMARY[1]+PRIMARY[2]+PRIMARY[3])
    w1,w2,extension=map(set,[PRIMARY['winner1'],PRIMARY['winner2'],PRIMARY['long']])
    RUN['same_symbol_entry_exit']=dict(all_displays_studies_1_2=len(set(PRIMARY[1])&set(PRIMARY[2])),
                    gain_studies_1_2=len(w1&w2),gain_study1_and_long=len(w1&extension),
                    gain_study2_and_long=len(w2&extension),all_three=len(w1&w2&extension),
                    union_three=len(w1|w2|extension))
    RUN['primary_mark_counts']=dict(collections.Counter(v['mark'] for v in rows))
    RUN['safety']=dict(matching_rows=len(rows),passed_protocol=sum(r['passed_protocol'] for r in rows),
                   priced_positive_under_stress=sum(positive(r['stress']) for r in rows),
                   unpriced_already_100=sum(r['sales']>=100 and r['gap'] is not None for r in rows),
                   eligible_for_execution=False)
    # Verify that the separately sealed synthetic reserve experiment supplies no additional trading evidence.
    stamp=obj('teams/floors/receipt.json')
    data=obj('teams/floors/proof.json',stamp['sha256']['proof.json'])
    cases=data['cases']
    eq([len(cases),len(indexed(cases,'case')),len(data['events'])],[768]*3,'synthetic cases')
    eq([data['qualified_restarts'],data['independently_confirmed_trades'],data['unique_market_observations'],
        sum(c['actual_approved'] for c in cases),sum(c['conditional_seeds'] for c in cases if c['order_cap']=='original')],
        [0]*5,'synthetic evidence boundary')
    RUN['synthetic_only']=dict(cases=len(cases),events=sum(len(series) for series in data['events'].values()),
                 cases_with_conditional_seed=sum(c['conditional_seeds']>0 for c in cases),
                 total_conditional_seeds=sum(c['conditional_seeds'] for c in cases),
                 conditional_seeds_original_limits=0,independently_confirmed_trades=0,qualified_restarts=0)

def comparison(observed,expected):
    eq(observed['scope'],'simulation only','scope')
    eq(observed['eligible_for_execution'],False,'authority')
    rows=observed['series']
    eq(len(indexed(rows,'observation','site','id')),54,'row inventory')
    for row in rows:
        need(row['passed_protocol'] is False and row['quick']['published'] is False,'false promotion')
        need(not all(row['protocol'].values()),'failed gate hidden')
        if row['gap'] is not None:
            eq([row['primary'],row['omit'],row['mark']],[None,None,'unpriced'],'missing trade')
        if row['reference'] is None:
            eq(row['quick']['benchmark'],None,'benchmark unknown')
    eq(observed,expected,'entire published report')

def falsification(expected):
    def reject(label,action):
        try: action()
        except ValueError: CHALLENGES.append(label)
        else: raise AssertionError(label)
    def challenge(label,keys,value):
        changed=json.loads(serialized(expected))
        cur=changed
        for k in keys[:-1]:cur=cur[k]
        cur[keys[-1]]=value
        reject(label,lambda: comparison(changed,expected))
    rows=expected['series']
    idx=lambda st,site,arm:next(i for i,v in enumerate(rows) if (v['observation'],v['site'],v['id'])==(st,site,arm))
    g=idx(1,'solana',1)
    winner=idx(2,'majors','fixed')
    third=idx(3,'earlier',13)
    challenge('execution switch',['eligible_for_execution'],True)
    challenge('integer as boolean',['eligible_for_execution'],0)
    challenge('duplicate series',['series',1],rows[0])
    challenge('dropped series',['series'],rows[:-1])
    challenge('one microdollar change',['series',winner,'primary'],77813)
    challenge('favorable expense substitution',['series',winner,'stress'],rows[winner]['lower'])
    challenge('pretend first-gate success',['series',winner,'passed_protocol'],True)
    challenge('price gap counted as zero',['series',g,'primary'],0)
    challenge('closed-only value treated as final',['series',g,'primary'],rows[g]['closed'])
    challenge('112 sales override missing price',['series',g,'quick','published'],True)
    challenge('unavailable BTC replaced with endpoints',['series',third,'reference'],rows[third]['endpoint_ref'])
    challenge('resets substituted for continuous history',['series',third,'primary'],0)
    challenge('unknown treated as failing measured benchmark',['series',third,'quick','benchmark'],False)
    challenge('synthetic success',['counts','3','gain'],1)
    challenge('weaker coverage requirement',['earlier','months'],17)
    challenge('12 bp loss omitted',['stress',12],2632)
    challenge('ZEC re-selection replaced with subtraction',['extended','omit_ZEC','standard',0],-210069)
    challenge('long hold retagged as independent',['series',winner,'limitation'],'new_history')
    challenge('idle treated as market success',['series',idx(2,'majors','cash'),'mark'],'gain')
    challenge('fees altered',['series',winner,'cost'],0)
    sample=obj('run01/arm-10.json')['books']['majors']['outcomes']
    v=next(r for r in sample if r['phase']=='later' and r['scenario']=='standard')
    def damage(label,k,increment):
        event=list(v['trades'][0])
        event[k]+=increment
        reject(label,lambda: ledger('one','majors',10,v['start'],v['end'],'standard',[event]))
    damage('wrong ticket',5,10000)
    damage('wrong cash carried',8,1)
    damage('wrong sale time',3,3600)
    damage('buy before delayed entry',2,-3600)
    damage('wrong settled change',7,1)
    reject('same trade twice',lambda: ledger('one','majors',10,v['start'],v['end'],'standard',[v['trades'][0]]*2))
    reject('duplicate keys',lambda: indexed([{'k':1}]*2,'k'))

def run():
    need(sys.version_info[:2]==(3,12),'use Python 3.12')
    pins=obj('crosscheck/Initial.json')
    for name,h in pins.items(): raw(name,h)
    raw('crosscheck/assess.py','05775afc69c8e2669893483f4e3f10d000477914559ab49690ca48dfc9d4d6e4')
    supp=obj('crosscheck/Study3.json')
    published=obj('crosscheck/Results.json')
    one,plan,labels=first()
    two=second(plan)
    three,chart=third(supp,plan,labels)
    long,curve=extended_and_curve()
    counts={str(i):dict(collections.Counter(x['mark'] for x in subset)) for i,subset in enumerate((one,two,three),1)}
    expected=dict(counts=counts,earlier=chart,original=pins,supplement=supp,extended=long,stress=curve,series=one+two+three,
                  eligible_for_execution=False,scope='simulation only')
    comparison(published,expected)
    scope_and_reuse(expected['series'])
    stable=dict(COUNT)
    falsification(expected)
    eq(dict(COUNT),stable,'corrupt rows cannot enter counts')
    RUN.update(scenarios=stable,measure='integer microdollars',counts=counts,earlier=chart,extended=long,
               false_claims_rejected=CHALLENGES,full_report_sha256=sha(serialized(expected)),files=HASHES,
               checker=sha(Path(__file__).read_bytes()),python=sys.version.split()[0])
    eq(RUN['full_report_sha256'],PINS['crosscheck/Results.json'],'byte-for-byte reconstruction')
    print(json.dumps({k:v for k,v in RUN.items() if k not in ('files','missing_price_clusters')},indent=2))
    return RUN

if __name__=='__main__':
    result=run()
    path=HOME/'Receipt.json'
    payload=(json.dumps(result,indent=2,sort_keys=True)+'\n').encode()
    if sys.argv[1:]==['record']:
        with path.open('xb') as out: out.write(payload)
    elif sys.argv[1:] not in ([],['verify']):
        raise ValueError('record or verify')
    if sys.argv[1:] or path.exists():
        need(path.read_bytes()==payload,'receipt differs')
        print('Verified',sha(payload))

