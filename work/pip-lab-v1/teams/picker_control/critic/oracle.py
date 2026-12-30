"""Broad-only PIP-202 independent schedule reconstruction. No lead code or outputs."""
from collections import defaultdict,Counter
from fractions import Fraction
from functools import lru_cache
from datetime import datetime,timedelta,timezone
from itertools import product,combinations
from statistics import median
from pathlib import Path
import csv,json,math,random,sys,hashlib
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from fixtures import HERE,SRC,ROOT,H,FEES,START,FLAT,check_runtime,digest,read,save,write_table,raw_net,stamp,month
UTC=timezone.utc
ALL=tuple(range(1,13))
SIZES=('Growth','Flat')
DURATIONS=(24,12,24,12,48,12,24,24,12,96,24,24)
PHASES=('explore','validation','later')
DATES={'explore':('2024-08','2025-08'),'validation':('2025-08','2026-02'),'later':('2026-02','2026-08')}
BOOKS={}
OFFER=defaultdict(list)
HOLD={}
UNITS='integer microdollars unless labeled'


def archived(name):
    with (SRC/name).open(encoding='utf-8',newline='') as f:
        return [r for r in csv.DictReader(f) if r['group']=='majors']


def compare(row, **fields):
    for k,v in fields.items():
        a=row[k]
        string=lambda x:'' if x is None else str(x)
        assert string(a)==string(v),(k,a,v,row)


def source():
    # Enforce the two receipts and all local hashes. Do not open any external sources.
    for filename,h in read(HERE/'FixtureReceipt.json')['sha256'].items():
        assert digest(HERE/filename)==h,filename
    manifest=read(ROOT/'Freeze.json')['sha256']
    issued=read(SRC/'Receipt.json')['files']
    for name,h in manifest.items():
        assert digest(ROOT/name)==h,name
        if name.startswith('../growing_book/') and not name.endswith('/Receipt.json'):
            assert issued[Path(name).name]==h
    data=read(SRC/'Calendars.json')
    assert data['labels'][9]=='Long hold'
    assert not archived('MissingHours.csv')
    controls=read(SRC/'Controls.json')
    source_counts={}
    OFFER.clear()
    BOOKS.clear()
    HOLD.clear()
    for phase,(begin,end) in DATES.items():
        control=data['controls']['majors/'+phase]
        assert control['left']==begin and control['right']==end and control['symbol']=='SOLUSDT'
        ratio=control['last']/control['first']
        assert ratio==control['ratio'] and ratio>0
        if phase!='explore':
            for cost in FEES:
                gross,credit,net=raw_net(FLAT,ratio,cost)
                compare(controls[f'majors/{phase}/{cost}'],sol_net=net,sol_final=START+net,
                        entry=stamp(begin)+H,exit=stamp(end)-H,stake=FLAT,sol_costs=gross-net,
                        sol_gross=gross,cash=START,symbol='SOLUSDT')
                HOLD[phase,cost]=net
        stats=Counter()
        for role in ALL:
            book=data['calendars'][f'majors/{phase}/{role:02d}']
            assert book['earliest']==stamp(begin) and book['right']==stamp(end)
            assert book['role']==role and book['duration']==DURATIONS[role-1]
            assert book['audit']['reviews']==(stamp(end)-stamp(begin))//(6*H)
            assert book['audit']['unreviewed']==0
            previous=stamp(begin)-1
            cash=START
            counts=Counter()
            for e in book['events']:
                assert e['decision']>previous and e['decision']%(6*H)==0
                assert e['entry']==e['decision']+H and e['observed']%H==0
                assert e['entry']<=e['observed']<stamp(end)
                assert e['entry']+book['duration']*H<stamp(end)
                # The compact interval reconstruction is valid only on the complete broad tapes.
                assert e['kind'] in ('time','stop') and 0<e['ratio']<math.inf
                assert e['observed']<=e['entry']+book['duration']*H
                if e['kind']=='time':
                    assert e['observed']==e['entry']+book['duration']*H
                stake=min(62,(min(820000,cash//10)-6200)//10000)*10000
                assert stake>=420000 and stake==e['native']
                net=raw_net(stake,e['ratio'],'standard')[2]
                assert net==e['net']
                cash+=net
                previous=e['observed']
                counts[e['kind']]+=1
                OFFER[phase,month(e['decision']),role].append(e)
            for k in ('stop','time','no_entry','unpriced'):
                assert counts[k]==book['audit'].get(k,0)
            stats.update(counts)
            BOOKS[phase,role]=book
        source_counts[phase]=dict(stats)
    return source_counts


def labels(phase):
    now=datetime.fromtimestamp(stamp(DATES[phase][0]),UTC)
    past=[(now-timedelta(hours=1)).strftime('%Y-%m')]
    while now.timestamp()<stamp(DATES[phase][1]):
        past.append(now.strftime('%Y-%m'))
        now=(now+timedelta(days=32)).replace(day=1)
    assert len(past)==7
    return tuple(past)


def selection(phase):
    dates=labels(phase)
    rows={(r['month'],int(r['role'])):r for r in archived('Scores.csv') if r['phase']==phase}
    old={r['month']:r for r in archived('Choices.csv') if r['phase']==phase}
    old_json=read(SRC/'Choices.json')['majors/'+phase]
    assert len(rows)==72 and len(old)==len(old_json)==6
    report=[]
    chosen=[]
    positive=[]
    example=[]
    seed=random.Random(202)
    for n,(prior,current) in enumerate(zip(dates,dates[1:])):
        origin=phase if n else PHASES[PHASES.index(phase)-1]
        begin,cutoff=stamp(prior),stamp(current)
        scores={}
        native=boundary=pending=carried=0
        for role in ALL:
            b=BOOKS[origin,role]
            assert b['earliest']<=begin and b['right']>=cutoff
            source=[x for x in b['events'] if x['decision']<cutoff]
            known=[x for x in source if begin<=x['observed']<cutoff-H]
            wait=sum(x['observed']>=cutoff-H for x in source)
            edge=sum(x['observed']==cutoff-H for x in source)
            prior_open=sum(x['decision']<begin for x in known)
            latest=max([x['observed']+H for x in known],default=None)
            total=sum(x['net'] for x in known)
            scores[role]=total
            status='idle' if not known else 'positive' if total>0 else 'nonpositive'
            compare(rows[current,role],prior_month=prior,source_phase=origin,score=total,known_net=total,
                    closed=len(known),pending=wait,boundary=edge,status=status,no_entry=0,
                    earlier_opens=prior_open,gap=None,latest_known=latest)
            native+=len(known)
            pending+=wait
            boundary+=edge
            carried+=prior_open
        pool=tuple(r for r in ALL if scores[r]>0)
        winner=sorted(pool,key=lambda r:(-scores[r],r))[0] if pool else 0
        assert winner==old_json[current]
        for r in ALL:
            compare(rows[current,r],chosen=int(winner==r))
        compare(old[current],role=winner,prior_month=prior,source_phase=origin,roles_eligible=12,
                roles_positive=len(pool),prior_pending=pending,prior_sales_all=native,
                prior_end_hour_omitted=boundary,prior_canceled=0)
        chosen.append(winner)
        positive.append(pool or (0,))
        example.append(seed.choice(pool) if pool else 0)
        report.append(dict(month=current,prior=prior,source=origin,known_sales=native,
                           earlier_entries=carried,pending=pending,boundary=boundary,positive=pool,
                           winner=winner,score=scores.get(winner),seeded=example[-1]))
    return tuple(chosen),tuple(positive),tuple(example),report


def cents(capital,size):
    return FLAT if size=='Flat' else int(Fraction(capital*31,4000000))*10000


@lru_cache(None)
def candidate_events(phase,schedule):
    offers=[]
    for label,role in zip(labels(phase)[1:],schedule,strict=True):
        if role:
            assert role in ALL
            offers.extend((role,event) for event in OFFER[phase,label,role])
    return tuple(offers)


def simulate(phase,schedule,size,cost):
    # Compact schedule method. A closed lot's cash can affect the next allowed
    # opportunity only after the prior observation stamp. Intervening starts are skipped.
    fee=FEES[cost][1]
    cash=peak=START
    records=[]
    decisions={}
    blocked_until=0
    peak_draw=0
    moves=Counter()
    assets=Counter()
    by_month=Counter()
    dd=Fraction(0)
    for role,ev in candidate_events(phase,schedule):
        t=ev['decision']
        if t<=blocked_until:
            decisions[t]=('overlap',None)
            moves['overlap']+=1
            continue
        stake=cents(cash,size)
        if stake<420000 or stake+2*fee>cash//10:
            status='minimum' if stake<420000 else 'limit'
            decisions[t]=(status,stake)
            moves['denied']+=1
            continue
        assert cash>=stake+2*fee
        gross,credit,net=raw_net(stake,ev['ratio'],cost)
        decisions[t]=('bought',stake)
        blocked_until=ev['observed']
        receipt=credit-fee
        debit=stake+fee
        delivered=cash-debit+receipt
        assert delivered==cash+net
        records.append(dict(role=role,decision=t,entry=ev['entry'],kind=ev['kind'],symbol=ev['symbol'],
            observed=ev['observed'],ratio=ev['ratio'],stake=stake,settled_before=cash,settled_after=delivered,
            fee=fee,debit=debit,available_open=cash-debit,gross=gross,fees=gross-net,receipt=receipt,credit=credit,net=net))
        cash=delivered
        assets[ev['symbol']]+=net
        by_month[month(ev['observed'])]+=net
        moves['hours']+=(ev['observed']-ev['entry'])//H+1
        moves['cross']+=month(ev['observed'])!=month(ev['entry'])
        moves['costs']+=gross-net
        peak=max(peak,cash)
        peak_draw=max(peak_draw,peak-cash)
        dd=max(dd,Fraction(peak-cash,peak))
    net=cash-START
    assert net==sum(by_month.values())==sum(assets.values())==sum(t['net'] for t in records)
    summary=dict(complete=True,net=net,final=cash,booked=net,fees=moves['costs'],gross=net+moves['costs'],
         sales=len(records),purchases=len(records),scheduled=len(decisions),rejected=moves['denied'],
         exposed_hours=moves['hours'],cross_month_sales=moves['cross'],peak=peak,drawdown=peak_draw,
         drawdown_pct=round(float(100*dd),9),missing=0,source_censored=0,
         without_best=net-max([0]+[t['net'] for t in records]),without_asset=net-max([0]+list(assets.values())),
         without_month=net-max([0]+list(by_month.values())),wins=sum(t['net']>0 for t in records),
         stake_total=sum(t['stake'] for t in records),paid=sum(t['debit'] for t in records),
         closed_credits=sum(t['receipt'] for t in records),cash_months=schedule.count(0),
         switches=sum(i!=j for i,j in zip(schedule,schedule[1:])),
         direct_switches=sum(i!=j and i*j>0 for i,j in zip(schedule,schedule[1:])))
    return summary,records,decisions


def monthly(phase,schedule,history):
    summary,orders,decisions=history
    dates=labels(phase)[1:]
    exposure=Counter()
    for row in orders:
        for hour in range(row['entry'],row['observed']+H,H):
            exposure[month(hour)]+=1
    results=[]
    opening=available=START
    for m,role in zip(dates,schedule,strict=True):
        new=[x for x in orders if month(x['entry'])==m]
        exits=[x for x in orders if month(x['observed'])==m]
        remaining=[x for x in orders if month(x['entry'])<=m<month(x['observed'])]
        assert len(remaining)<=1
        delta=sum(x['net'] for x in exits)
        paid=sum(x['debit'] for x in new)
        received=sum(x['receipt'] for x in exits)
        available+=received-paid
        assert available+sum(x['debit'] for x in remaining)==opening+delta
        results.append(dict(month=m,role=role,status='gain' if delta>0 else 'loss' if delta<0 else 'flat',
            opening_settled=opening,ending_settled=opening+delta,known_net=delta,net=delta,available=available,
            debits=paid,receipts=received,purchases=len(new),sales=len(exits),open_at_end=len(remaining),
            carried_role=remaining[0]['role'] if remaining else None,
            from_prior_month=sum(month(x['entry'])!=m for x in exits),exposed_hours=exposure[m],
            blocked=sum(month(t)==m and v[0] in ('minimum','limit') for t,v in decisions.items())))
        opening+=delta
    assert opening==available==summary['final']
    return results


def reviews(phase,schedule,history):
    _,orders,decisions=history
    events={e['decision']:e for _,e in candidate_events(phase,schedule)}
    policy=dict(zip(labels(phase)[1:],schedule))
    booked=START
    next_sale=0
    for t in range(*map(stamp,DATES[phase]),6*H):
        while next_sale<len(orders) and orders[next_sale]['observed']<t:
            booked+=orders[next_sale]['net']
            next_sale+=1
        cur=orders[next_sale] if next_sale<len(orders) and orders[next_sale]['decision']<t else None
        label=month(t)
        role=policy[label]
        fallback='cash' if role==0 else 'occupied' if cur else 'no_start'
        action,request=decisions.get(t,(fallback,None))
        yield dict(month=label,decision=t,role=role,scheduled=int(t in decisions),symbol=events.get(t,{}).get('symbol'),
                   held_role=cur['role'] if cur else None,source_unavailable=0,prior_settled=booked,
                   free_before=booked-cur['debit'] if cur else booked,request=request,action=action)


def original():
    indexed={}
    k=lambda r:(r['phase'],r['policy'],r['sizing'],r['cost'])
    for name in ('Positions','Reviews','Months'):
        groups=defaultdict(list)
        for r in archived(name+'.csv'):
            groups[k(r)].append(r)
        indexed[name]=groups
    accounts=[r for r in read(SRC/'Accounts.json') if r['group']=='majors']
    counts=Counter()
    for row in accounts:
        phase,policy,size,cost=k(row)
        actual=selection(phase)[0]
        plan=actual if policy=='Monthly' else tuple(11 if x or policy=='Role11' else 0 for x in actual)
        outcome=simulate(phase,plan,size,cost)
        compare(row,**outcome[0])
        counts['accounts']+=1
        for name,expected in [('Positions',outcome[1]),('Months',monthly(phase,plan,outcome)),
                              ('Reviews',reviews(phase,plan,outcome))]:
            for saved,computed in zip(indexed[name][k(row)],expected,strict=True):
                compare(saved,**computed)
                counts[name]+=1
    assert counts['accounts']==36
    return dict(counts)


def schedules(phase):
    chosen,pool,example,report=selection(phase)
    policies={'Monthly':chosen,'Seeded':example}
    for n in ALL:
        policies[f'Always{n:02}']=(n,)*6
        policies[f'Matched{n:02}']=tuple(n if r else 0 for r in chosen)
    positive=list(product(*pool))
    patterns=[tuple(10 if i in subset else 0 for i in range(6)) for subset in combinations(range(6),sum(bool(x) for x in chosen))]
    assert policies['Matched10'] in patterns and chosen in positive and example in positive
    assert (len(positive),len(patterns))==((300,1) if phase=='validation' else (20,15))
    return policies,positive,patterns,report


def token(plan):
    return '-'.join(f'{r:02}' for r in plan)


def matchkey(pos):
    return tuple(pos[k] for k in ('symbol','decision','entry','observed','kind'))


def fingerprint(records):
    return hashlib.sha256(json.dumps([matchkey(p) for p in records],separators=(',',':')).encode()).hexdigest()


def distribution(group,series,actual):
    values=[series[item]['net'] for item in group]
    selected=series[actual]['net']
    return dict(count=len(group),sum_net=sum(values),mean_net=str(Fraction(sum(values),len(values))),
                median_net=median(values),minimum=min(values),maximum=max(values),distinct_net=len(set(values)),
                above_cash=sum(x>0 for x in values),equal_cash=values.count(0),below_cash=sum(x<0 for x in values),
                above_actual=sum(x>selected for x in values),equal_actual=values.count(selected),
                below_actual=sum(x<selected for x in values),actual_net=selected,
                distinct_purchase_sets=len({series[s]['order_identity'] for s in group}))


def inspect_paths():
    counts=source()
    original_totals=original()
    paths=[]
    named=[]
    evidence={}
    for phase in ('validation','later'):
        plans,choices,masks,report=schedules(phase)
        phase_record=dict(choices=report,uniform_paths=len(choices),masks=len(masks),
              comparisons={},forced_positive=sum(len(x['positive'])==1 for x in report),
              forced_cash=sum(len(x['positive'])==0 for x in report),seeded=plans['Seeded'])
        for size,cost in product(SIZES,FEES):
            group=sorted(set(plans.values())|set(choices)|set(masks))
            state={}
            for schedule in group:
                summary,orders,_=simulate(phase,schedule,size,cost)
                state[schedule]=dict(**summary,order_identity=fingerprint(orders))
                paths.append(dict(phase=phase,size=size,cost=cost,schedule=token(schedule),
                                  positive=int(schedule in choices),timing=int(schedule in masks),
                                  **state[schedule]))
            for label,schedule in plans.items():
                named.append(dict(phase=phase,size=size,cost=cost,policy=label,schedule=token(schedule),
                                  **state[schedule]))
            m=plans['Monthly']
            m10=plans['Matched10']
            always=plans['Always10']
            flat_choices=[plans[f'Matched{i:02}'] for i in ALL]
            phase_record['comparisons'][f'{size}/{cost}']=dict(
               uniform_positives=distribution(choices,state,m),uniform_matched=distribution(flat_choices,state,m),
               timing=distribution(masks,state,m10),selector_net=state[m]['net'],
               long_matched=state[m10]['net'],long_always=state[always]['net'],
               seeded=state[plans['Seeded']]['net'],sol=HOLD[phase,cost],
               same_as_matched10=m==m10,unique_schedules=len(group))
        evidence[phase]=phase_record
    write_table('Paths.csv',paths)
    write_table('Named.csv',named)
    save('Independent.json',dict(units=UNITS,sources=counts,prior=original_totals,
         results=evidence,sha256={n:digest(HERE/n) for n in ['oracle.py','fixtures.py','FixtureReceipt.json','Paths.csv','Named.csv']}))
    for phase in evidence:
        print(phase,evidence[phase]['comparisons']['Growth/standard'])
    print('prior',original_totals,'paths',len(paths),'named policies',len(named))


if __name__=='__main__':
    check_runtime()
    inspect_paths()
