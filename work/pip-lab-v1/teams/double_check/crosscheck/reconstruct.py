"""Independent PIP-203 replay and all-pairs comparison of settled equity observations."""
from collections import defaultdict
import csv
from datetime import datetime, UTC
import hashlib
import itertools
import json
import math
from pathlib import Path
import struct
import sys


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
LAB = PROJECT.parent.parent
ROUND = LAB/'run01'
GROW = PROJECT.parent/'growing_book'
SEED = 8_000_000
MAX = 620_000
FIXED = 3100
H = 3600
PHASES = ('explore','validation','later')
GROUPS = ('majors','solana')
ROLES = range(1,13)
HASHES = {
    'protocol.json':'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0',
    'run01/receipt.json':'d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e',
    'teams/growing_book/Receipt.json':'4af28dae7e7ad6082e0b84c80b9c5eef2b299c1bd26289fb8c8e47e5f76a87e5',
}
FREEZE='2b7eaa0b9a91882de930e8cac6dfd791caaa846300cc65c3a91e95bc9d7f5901'


def check(condition, why):
    if not condition:
        raise ValueError(why)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def table(path):
    with path.open(encoding='utf-8',newline='') as stream:
        return list(csv.DictReader(stream))


def save(name,content):
    path = HERE/name
    check(path.parent==HERE and path.resolve()==path, 'output')
    data = (json.dumps(content,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    if not path.exists():
        with path.open('xb') as stream:
            stream.write(data)
    check(path.read_bytes()==data,'mismatched output '+name)
    return sha(path)


def sources():
    check(sha(PROJECT/'Freeze.json')==FREEZE,'PIP-203 freeze')
    original = read(PROJECT/'Freeze.json')
    for group,directory in (('design',PROJECT),('inputs',LAB)):
        for path,digest in original[group].items():
            check(sha(directory/path)==digest,'PIP-203 original '+path)
    evidence = dict(HASHES)
    for filename,digest in HASHES.items():
        check(sha(LAB/filename)==digest,filename)
    protocol = read(LAB/'protocol.json')['data']
    receipt = read(ROUND/'receipt.json')
    check(receipt['plan']==HASHES['protocol.json'] and protocol['start']==SEED
          and protocol['scenarios'][0]==['standard',20,FIXED], 'Round 1 plan')
    evidence['Study.md'] = protocol['spec']
    evidence['run01/outcomes.json'] = receipt['digest']
    for record in receipt['records']:
        evidence['run01/arm-%02d.json'%record['worker']] = record['sha']
    for group in GROUPS:
        for ext in ('bin','json'):
            evidence['inputs/'+group+'.'+ext] = protocol['sources'][group][ext]
    old = read(GROW/'Receipt.json')
    for name in ('Plan.md','Coverage.md','Positions.csv','Accounts.json','Reviews.csv','Choices.json',
                 'Calendars.json','Scores.csv','Controls.json','Months.csv',
                 'second_reader/Reconstruction.json','second_reader/Match.json'):
        evidence['teams/growing_book/'+name] = old['files'][name]
    for filename,digest in evidence.items():
        check(sha(LAB/filename)==digest,'input '+filename)
    cross = read(GROW/'second_reader/Match.json')
    check(cross['independent']==old['files']['second_reader/Reconstruction.json'] and
          old['reader']==old['files']['second_reader/Match.json'] and
          cross['calendar']==old['files']['Calendars.json'], 'second reader')
    return evidence


def start(month):
    return int(datetime.fromisoformat(month+'-01T00:00:00+00:00').timestamp())


def label(value):
    return datetime.fromtimestamp(value,UTC).strftime('%Y-%m')


def clock(index):
    y,m = divmod(index,12)
    return '%04d-%02d'%(y,m+1)


def month_number(month):
    year,mon = map(int,month.split('-'))
    return 12*year+mon-1


def hours(group):
    meta = read(LAB/'inputs'/(group+'.json'))
    packed = (LAB/'inputs'/(group+'.bin')).read_bytes()
    width = struct.calcsize('<7d')
    check(len(packed)==width*meta['hours']*len(meta['symbols']) and
          meta['end']-meta['start']==meta['hours']*H and meta['group']==group,
          'hourly dimensions')
    tape = {}
    for i,symbol in enumerate(meta['symbols']):
        upper,lower = (i+1)*width*meta['hours'],i*width*meta['hours']
        bars = {}
        for k,data in enumerate(struct.iter_unpack('<7d',packed[lower:upper])):
            if not any(data):
                continue
            op,hi,lo,cl,volume,count,buy = data
            check(all(math.isfinite(x) for x in data) and 0<lo<=min(op,cl)<=max(op,cl)<=hi
                  and count>0 and count.is_integer() and volume>0 and 0<=buy<=volume,'invalid bar')
            bars[meta['start']+k*H] = (op,lo)
        tape[symbol] = bars
    return tape


def price(bars,decision,span):
    first = decision+H
    last = first+span*H
    if first not in bars:
        return 'no_entry',first,None
    bought = bars[first][0]
    for t in range(first,last+H,H):
        if t not in bars:
            return 'unpriced',t,None
        op,low = bars[t]
        if t==last:
            return 'time',t,op/bought
        if low<=0.85*bought:
            return 'stop',t,min(op/bought,0.85)
    raise AssertionError('unreachable')


def cash_flow(stake,ratio):
    debit = stake+FIXED
    receipt = math.floor(stake*((10_000-20)/10_000)**2 * ratio)-FIXED
    return debit, receipt, receipt-debit


def ticket(capital,growth):
    if growth:
        # 7.75 percent, converted from millionths to cents before truncation.
        return (capital*775//100_000_000)*10_000
    maximum = min(820_000,capital//10)
    return min(MAX,(maximum-2*FIXED)//10_000*10_000)


def check_size(size,capital,growth):
    return size==ticket(capital,growth) and size>=420_000 and size+2*FIXED<=capital//10


def sale(event, opening, size, role, ratio):
    debit, receipt, amount = cash_flow(size,ratio)
    return dict(role=role,decision=event['decision'],symbol=event['symbol'],entry=event['decision']+H,
                when=event['observed'],kind=event['kind'],size=size,before=opening,
                debit=debit,receipt=receipt,net=amount,cash=opening+amount)


def extrema(left,settlements):
    # Enumerate all ordered pairs. Equal declines retain the earliest high, then earliest low.
    chain = [(left,SEED)]+list(settlements)
    check(all(t<u for (t,x),(u,y) in zip(chain,chain[1:])), 'unordered settlement')
    apex_time,apex = max(chain,key=lambda item:item[1])
    high_time = low_time = left
    high = low = SEED
    fall = 0
    for (t,x),(u,y) in itertools.combinations(chain,2):
        if x-y>fall:
            high_time,high,low_time,low,fall = t,x,u,y,x-y
    regained = next((t for t,v in chain if t>low_time and v>=high),None) if fall else None
    doubled = next((t for t,v in chain if v>=2*SEED),None)
    return dict(peak=apex,peak_time=apex_time,high_before_draw=high,high_time=high_time,
                low=low,low_time=low_time,draw=fall,recovered=regained,doubled=doubled)


def summarize(left,history,unknown,canceled,control):
    cash = SEED
    points=[]
    for trade in history:
        check(trade['before']==cash and trade['net']==trade['receipt']-trade['debit'],'cash identity')
        cash -= trade['debit']
        cash += trade['receipt']
        check(trade['cash']==cash and (unknown is None or trade['when']<unknown),'settled cash')
        points.append((trade['when'],cash))
    result = extrema(left,points)
    result.update(n=len(points),first=points[0][0] if points else None,last=points[-1][0] if points else None,
                  prefix=cash,end=cash if unknown is None else None,unknown=unknown,
                  canceled=canceled,hold_sol=control)
    return result


def one_calendar(original, schedule, tape, role, span, left, right):
    check((schedule['duration'],schedule['role'],schedule['earliest'],schedule['right'])==
          (span,role,left,right), 'calendar bounds')
    check(original['scenario']=='standard' and original['bps']==20 and original['fee']==FIXED and
          original['id']==role and (start(original['start']),start(original['end']))==(left,right),
          'arm header')
    capital = SEED
    history=[]
    seated=None
    canceled=[]
    last=left-1
    for event in schedule['events']:
        decision = event['decision']
        size = event['native']
        check(seated is None and last<decision and decision%(6*H)==0 and
              event['entry']==decision+H and event['entry']+span*H<right,'overlap or boundary')
        check(check_size(size,capital,False),'original size')
        result,t,ratio = price(tape[event['symbol']],decision,span)
        check((result,t,ratio)==(event['kind'],event['observed'],event['ratio']), 'calendar outcome')
        last = t
        if result=='no_entry':
            check(event['net'] is None, 'charged cancellation')
            canceled.append(decision)
            continue
        if result=='unpriced':
            check(event['net'] is None,'unpriced credit')
            seated = dict(decision=decision,entry=decision+H,asset=event['symbol'],size=size,unknown=t)
            continue
        row = sale(event,capital,size,role,ratio)
        check(row['net']==event['net'], 'prior calendar pnl')
        capital = row['cash']
        expected = [decision,row['symbol'],row['entry'],t,result,size,round(ratio,12),row['net'],capital]
        check(expected==original['trades'][len(history)], 'Round 1 trade')
        history.append(row)
    check(len(history)==len(original['trades'])==original['n'] and
          capital-SEED==original['closed_net'] and len(canceled)==original['audit'].get('no_entry',0),
          'Round 1 cash or canceled')
    check(original['unresolved']==seated and original['net']==(None if seated else capital-SEED),
          'unresolved position')
    return history,canceled,seated


def elect(calendars,prior_month,current_month):
    left,cut = start(prior_month),start(current_month)
    prior_results = {}
    for role,book in calendars.items():
        late = book['earliest']>left or book['right']<cut
        known = [e for e in book['events'] if e['decision']<cut and e['observed']+H<cut]
        if late or any(e['kind']=='unpriced' for e in known):
            prior_results[role] = None
        else:
            prior_results[role] = sum(e['net'] for e in known if e['net'] is not None and e['observed']>=left)
    candidates = [(result,-role) for role,result in prior_results.items() if result and result>0]
    first = -max(candidates)[1] if candidates else 0
    return first,prior_results


def native_tie(key,events,previous):
    old = previous[key]
    check(len(events)==old['scheduled']==len(old['rows']),'PIP-187 count')
    for e,line in zip(events,old['rows'],strict=True):
        status = {'unpriced':'unresolved','no_entry':'canceled'}.get(e['kind'],e['kind'])
        check(line[:6]==[e['decision'],e['symbol'],e['native'],status,e['observed'],e['net']],
              'PIP-187 identity')


def archived_accounts(dataset):
    by_window=defaultdict(list)
    for row in dataset:
        if (row['policy'],row['sizing'],row['cost'])==('Monthly','Growth','standard'):
            by_window[row['group'],row['phase']].append(row)
    return by_window


def choices(group,phase,months,books,stored,reference,score_table):
    votes = {}
    preceding = PHASES[PHASES.index(phase)-1]
    for i,current in enumerate(months):
        prior = clock(month_number(current)-1)
        from_phase = phase if i else preceding
        selection, totals = elect(books[group,from_phase],prior,current)
        check(selection==stored[current]==(reference[current]['monthly'] or 0),'monthly selection')
        for role,value in totals.items():
            key=group,phase,current,role
            saved = score_table[key]
            check((int(saved['score']) if saved['score'] else None)==value and
                  int(saved['chosen'])==int(role==selection) and saved['source_phase']==from_phase and
                  saved['prior_month']==prior,'dated selection')
        votes[current]=selection
    return votes


def replay_growth(books,left,right,tape,votes,checks,positions,reviewed):
    index = {(r,e['decision']):e for r,book in books.items() for e in book['events']}
    missing = {r:e['observed'] for r,book in books.items() for e in book['events'] if e['kind']=='unpriced'}
    closed=[]
    canceled=[]
    pending = None
    settlement = SEED
    interrupted = None
    purchase = None
    for t, snapshot in zip(range(left,right,6*H),checks,strict=True):
        if pending and pending['when']<t:
            if pending['kind']=='unpriced':
                interrupted = pending['when']
                purchase = dict(size=pending['size'],unknown=interrupted,entry=pending['entry'],
                                asset=pending['symbol'],decision=pending['decision'])
            else:
                settlement=pending['cash']
                closed.append(pending)
                pending=None
        role=votes[label(t)]
        pick=index.get((role,t))
        blocked = role in missing and missing[role]+H<=t
        ask = None
        available = settlement-(pending['debit'] if pending else 0)
        held_role = pending['role'] if pending else None
        if interrupted:
            action='halted'
        elif role==0:
            action='cash'
        elif pending:
            action='overlap' if pick else 'occupied'
        elif blocked:
            interrupted=t
            action='censored'
        elif not pick:
            action='no_start'
        else:
            ask=ticket(settlement,True)
            if ask<420_000:
                action='minimum'
            elif not check_size(ask,settlement,True):
                action='limit'
            else:
                status,when,raw = price(tape[pick['symbol']],t,books[role]['duration'])
                check((pick['kind'],pick['observed'],pick['ratio'])==(status,when,raw),'monthly prices')
                if status=='no_entry':
                    action='no_entry'
                    canceled.append(t)
                else:
                    action='bought'
                    if status=='unpriced':
                        pending=dict(role=role,decision=t,entry=t+H,symbol=pick['symbol'],size=ask,
                                     kind=status,when=when,debit=ask+FIXED)
                    else:
                        pending=sale(pick,settlement,ask,role,raw)
        missing_before = bool(interrupted and action=='halted')
        expected = dict(month=label(t),decision=t,role=role,scheduled=int(pick is not None),
                        symbol=pick['symbol'] if pick else None,held_role=held_role,
                        source_unavailable=int(blocked),prior_settled=None if missing_before else settlement,
                        free_before=None if missing_before else available,request=ask,action=action)
        for field,value in expected.items():
            check(snapshot[field]==('' if value is None else str(value)),'review '+field)
    if pending and not interrupted:
        check(pending['when']<right,'position after window')
        if pending['kind']=='unpriced':
            interrupted=pending['when']
            purchase=dict(size=pending['size'],unknown=interrupted,entry=pending['entry'],
                          asset=pending['symbol'],decision=pending['decision'])
        else:
            closed.append(pending)
    independent = [p for p in reviewed['opportunities'] if p['action']=='closed']
    known = [p for p in positions if p['net']!='']
    for row,position,other in zip(closed,known,independent,strict=True):
        mapping = {'observed':'when','stake':'size','settled_before':'before','settled_after':'cash'}
        for field in ('role','decision','entry','observed','symbol','kind','stake','settled_before',
                      'debit','receipt','net','settled_after'):
            check(position[field]==str(row[mapping.get(field,field)]),'monthly position '+field)
        check(int(position['fee'])==FIXED and int(position['available_open'])==row['before']-row['debit']
              and int(position['credit'])==row['receipt']+FIXED, 'monthly fees')
        check((other['decision'],other['entry'],other['final'],other['symbol'],other['role'],
               other['event'],other['ticket'],other['net'],other['ending'])==
              (row['decision'],row['entry'],row['when'],row['symbol'],row['role'],row['kind'],
               row['size'],row['net'],row['cash']), 'prior second-reader comparison')
    return closed,canceled,interrupted,purchase


def passive(tape,group,left,right):
    bars = tape['SOLUSDT' if group=='majors' else 'SOLUSDC']
    check(left+H in bars and right-H in bars,'missing passive prices')
    return SEED+cash_flow(MAX,bars[right-H][0]/bars[left+H][0])[2]


def additional(left,rows,report,canceled,unpriced):
    first_gap=min([d+H for d in canceled]+([report['unknown']] if report['unknown'] else []),default=None)
    clean = [r for r in rows if first_gap is None or r['when']<first_gap]
    before = extrema(left,[(r['when'],r['cash']) for r in clean])
    gap_cost=0 if not unpriced else unpriced['size']+FIXED
    available=report['prefix']-gap_cost
    reserve=FIXED if unpriced else 0
    best=max([0]+[r['net'] for r in rows])
    without=None
    if report['end'] is not None:
        empty=next((i for i,r in enumerate(rows) if best and r['net']==best),None)
        retained=[r for i,r in enumerate(rows) if i!=empty]
        cash=SEED
        kept=[]
        for lot in retained:
            cash+=lot['net']
            kept.append((lot['when'],cash))
        check(cash==report['end']-best,'frozen removal')
        without=dict(removed=best,decision=None if empty is None else rows[empty]['decision'],
                     n=len(kept),end=cash,**extrema(left,kept))
    return dict(opening=left,canceled_decisions=canceled,first_missing_hour=first_gap,clean_n=len(clean),
                clean_peak=before['peak'],clean_peak_time=before['peak_time'],clean_hit=before['doubled'],
                elapsed_to_double_hours=None if report['doubled'] is None else (report['doubled']-left)//H,
                closest_shortfall=max(0,2*SEED-report['peak']),open_position=unpriced,
                open_debit=gap_cost,cash_outside=available,reserve=reserve,spare_after_reserve=available-reserve,
                closed_debits=sum(t['debit'] for t in rows),sale_receipts=sum(t['receipt'] for t in rows),
                draw_pct=100*report['draw']/report['high_before_draw'],
                gain_to_recover_pct=100*report['draw']/report['low'],
                gain_to_start_pct=None if report['end'] is None else
                    100*max(0,SEED-report['end'])/report['end'],
                gain_to_double_pct=None if report['end'] is None else
                    100*max(0,2*SEED-report['end'])/report['end'],without_best=without)


def calculate():
    spec=read(LAB/'protocol.json')['data']
    archives=read(GROW/'Calendars.json')['calendars']
    books={(g,p):{r:archives[f'{g}/{p}/{r:02d}'] for r in ROLES} for g in GROUPS for p in PHASES}
    votes=read(GROW/'Choices.json')
    readers=read(GROW/'second_reader/Reconstruction.json')
    scores={(r['group'],r['phase'],r['month'],int(r['role'])):r for r in table(GROW/'Scores.csv')}
    controls=read(GROW/'Controls.json')
    membership=read(PROJECT.parent/'skip_ceiling/Bounds.json')
    positions=archived_accounts(table(GROW/'Positions.csv'))
    checks=archived_accounts(table(GROW/'Reviews.csv'))
    summaries=archived_accounts(read(GROW/'Accounts.json'))
    native = {}
    for role in ROLES:
        arm=read(ROUND/f'arm-{role:02d}.json')
        check(arm['plan']==HASHES['protocol.json'] and arm['arm']==role, 'Round 1 identity')
        for group in GROUPS:
            for v in arm['books'][group]['outcomes']:
                if v['scenario']=='standard':
                    native[group,v['phase'],role]=v
    reports,details,rows,monthly={},{},{},{}
    for group in GROUPS:
        tape=hours(group)
        for ix,phase in enumerate(PHASES[1:],1):
            left_month,right_month=spec['periods'][group][ix:ix+2]
            left,right=start(left_month),start(right_month)
            months=[clock(i) for i in range(month_number(left_month),month_number(right_month))]
            same=passive(tape,group,left,right)
            check(same==controls[f'{group}/{phase}/standard']['sol_final']==
                  SEED+readers[group][phase]['standard']['sol']['net'], 'SOL hold')
            for role in ROLES:
                key=f'{group}|{role}|{phase}'
                original = native[group,phase,role]
                schedule = books[group,phase][role]
                history,lost,purchase=one_calendar(original,schedule,tape,role,spec['hours'][role-1],left,right)
                native_tie(key,schedule['events'],membership)
                unknown = purchase['unknown'] if purchase else None
                result=summarize(left,history,unknown,len(lost),same)
                check(result['draw']==original['draw'] and same==SEED+original['hold_sol'],'original totals')
                reports[key]=result
                rows[key]=history
                details[key]=additional(left,history,result,lost,purchase)
            key=f'{group}|growth|{phase}'
            print_key=f'{group}/{phase}'
            ref=readers[group][phase]
            assignment=choices(group,phase,months,books,votes[print_key],ref['choices'],scores)
            series=ref['standard']['scenarios']['Monthly']['Growth']
            window=(group,phase)
            history,lost,unknown,purchase=replay_growth(books[window],left,right,tape,assignment,
                                         checks[window],positions[window],series)
            previous, = summaries[window]
            result=summarize(left,history,unknown,len(lost),same)
            check((result['end'],result['n'],result['peak'],result['draw'],result['prefix'])==
                  (previous['final'],previous['sales'],previous['peak'],previous['drawdown'],
                   SEED+previous['booked']),'monthly totals')
            reports[key]=result
            rows[key]=history
            details[key]=additional(left,history,result,lost,purchase)
            monthly[key]=dict(assignment=assignment,checked_scores=len(assignment)*12,
                              checked_reviews=len(checks[window]),cross_month_sales=sum(
                                  label(r['entry'])!=label(r['when']) for r in history))
    check(len(reports)==52 and set(reports)==set(membership)|set(monthly), 'complete comparison set')
    return {'Results.json':reports,'Details.json':details,'Sales.json':rows,'Choices.json':monthly}


def tests():
    passed=[]
    def ok(label,condition):
        check(condition,label)
        passed.append(label)
    empty=summarize(10,[],None,1,SEED)
    ok('canceled entry does not debit or halt',empty['end']==SEED and empty['canceled']==1)
    ok('no sales',empty['first'] is None and empty['last'] is None and empty['draw']==0
       and empty['high_time']==empty['low_time']==empty['peak_time']==10)
    interrupted=summarize(10,[],80,0,SEED)
    context=additional(10,[],interrupted,[],{'size':MAX})
    ok('interruption hides endpoint',interrupted['end'] is None and interrupted['prefix']==SEED)
    ok('opening debit kept',context['open_debit']==623100 and context['cash_outside']==7376900
       and context['spare_after_reserve']==7373800)
    x=extrema(0,[(1,2*SEED),(2,SEED),(3,2*SEED),(4,3*SEED//2)])
    ok('interim hit followed by lower finish',x['doubled']==x['peak_time']==1 and x['recovered']==3)
    y=extrema(0,[(1,SEED-1),(2,SEED),(3,SEED-1),(4,SEED-1)])
    ok('earliest ties for draw',y['high_time']==0 and y['low_time']==1 and y['draw']==1)
    ok('first exact recovery',y['recovered']==2)
    z=extrema(0,[(1,SEED+5),(2,SEED+4),(3,SEED+6),(4,SEED+1),(5,SEED+5)])
    ok('no recovery until original high',z['draw']==5 and z['high_time']==3 and z['recovered'] is None)
    a=extrema(0,[(1,2*SEED-1),(2,2*SEED-1)])
    ok('one short of double',a['doubled'] is None)
    ok('no decline keeps opening pair',a['high_time']==a['low_time']==0 and a['recovered'] is None)
    b=extrema(0,[(1,SEED-6),(2,SEED+1),(3,SEED-5)])
    ok('first equal decline prevails',b['draw']==6 and b['low_time']==1 and b['peak_time']==2)
    ok('fixed size lower boundary',check_size(420000,4262000,False) and
       not check_size(420000,4261999,False))
    ok('growth rounds down in cents',ticket(SEED,True)==MAX and ticket(SEED-1,True)==610000
       and ticket(8600000,True)==660000)
    ok('too small blocked',not check_size(410000,5400000,True))
    ok('flat charges and haircut',cash_flow(MAX,1.)==(623100,614422,-8678))
    series={k*H:(100.,95.) for k in range(5)}
    series[0]=(90.,80.)
    series[4*H]=(102.,70.)
    ok('one hour lag and exit low ignored',price(series,0,3)==('time',4*H,1.02))
    ok('entry hour stop equality',price({**series,H:(100.,85.)},0,3)==('stop',H,.85))
    ok('adverse opening gap',price({**series,2*H:(80.,75.)},0,3)==('stop',2*H,.8))
    for h,status in ((1,'no_entry'),(2,'unpriced'),(4,'unpriced')):
        tape=series.copy()
        del tape[h*H]
        ok('gap '+str(h),price(tape,0,3)==(status,h*H,None))
    t=start('2026-01')
    def source(marker,amount,kind):
        return dict(earliest=start('2025-12'),right=t,events=[
            dict(decision=t-48*H,observed=t-marker*H,net=amount,kind=kind)])
    r={1:source(1,100,'time'),2:source(2,80,'time'),3:source(3,80,'time'),
       4:source(4,None,'unpriced'),5:source(5,None,'no_entry')}
    choice,totals=elect(r,'2025-12','2026-01')
    ok('choice strict to completed hour',totals[1]==0 and choice==2)
    ok('gap excludes only purchased record',totals[4] is None and totals[5]==0)
    # Exhaustively contrast the time-pair search with an incremental peak scan.
    sequences=0
    for bumps in itertools.product((-3,0,3),repeat=7):
        levels=list(itertools.accumulate(bumps,initial=SEED))
        extent=extrema(0,list(enumerate(levels[1:],1)))
        differences=[max(levels[:i+1])-v for i,v in enumerate(levels)]
        worst=max(differences)
        low=discovered=differences.index(worst)
        high=levels.index(levels[low]+worst)
        recovery=next((j for j in range(discovered+1,len(levels)) if levels[j]>=levels[high]),None)
        check((extent['draw'],extent['high_time'],extent['low_time'],extent['recovered'])==
              (worst,high,low,recovery if worst else None),'time-pair crosscheck')
        sequences+=1
    return dict(cases=passed,synthetic_series=sequences)


def main():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
          and sys.dont_write_bytecode, 'Python 3.12 -B -I -S')
    check(sys.argv[1:] in (['test'],['seal'],['run']),'test, seal or run')
    evidence=sources()
    checks=tests()
    print(len(checks['cases']),'synthetic cases and',checks['synthetic_series'],'settlement series')
    if sys.argv[1]=='test':
        return
    seal=HERE/'Seal.json'
    proof=dict(sha256={filename:sha(HERE/filename) for filename in
                      ('../Freeze.json','Method.md','reconstruct.py')},
               previous=evidence,tests=checks)
    if sys.argv[1]=='seal' and not seal.exists():
        save('Seal.json',dict(frozen=datetime.now(UTC).isoformat(),evidence=proof))
    check(read(seal)['evidence']==proof,'unsealed calculation')
    if sys.argv[1]=='seal':
        print('Sealed',sha(seal))
        return
    output=calculate()
    hashes={name:save(name,content) for name,content in output.items()}
    hashes['Seal.json']=sha(seal)
    print('Receipt',save('Receipt.json',dict(sha256=hashes,paths=len(output['Results.json']),
        fixed_sales=sum(len(v) for k,v in output['Sales.json'].items() if '|growth|' not in k),
        growth_sales=sum(len(v) for k,v in output['Sales.json'].items() if '|growth|' in k),
        growth_reviews=sum(v['checked_reviews'] for v in output['Choices.json'].values()))))


if __name__=='__main__':
    main()
