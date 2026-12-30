"""PIP-188. Independent public-aggregate replay, first retained version."""
import csv,hashlib,io,json,math,sys
from collections import Counter,defaultdict
from datetime import datetime,UTC
from decimal import Decimal
from fractions import Fraction as F
from itertools import accumulate,product
from pathlib import Path
from statistics import median

assert __debug__ and sys.version_info[:2]==(3,12)
here=Path(__file__).resolve().parent
teams=here.parents[1]
hashes={}
def read(rel):
    b=(teams/rel).read_bytes()
    hashes[rel]=hashlib.sha256(b).hexdigest()
    text=b.decode('utf-8')
    if rel.endswith('.csv'):return list(csv.DictReader(io.StringIO(text)))
    if rel.endswith('.jsonl'):return [json.loads(s) for s in text.splitlines()]
    return json.loads(text)
def match(obj,**values):
    for field,value in values.items():
        assert obj[field]==value,(key,field,obj[field],value)
def amount(s):
    return None if s=='' else F(Decimal(s))*1000000
def pair(f):
    return [f.numerator,f.denominator]
def near(raw,expected,mult=1):
    if expected is None:assert raw==''
    else:assert abs(F(Decimal(raw))*mult-expected)<=F(1,2000 if mult!=1 else 20000),(key,raw,expected)
def profit(size,ratio,i):
    return math.floor(size*(1-rates[i][0]/10000)**2*ratio)-size-2*rates[i][1]

rates=[(20,3100),(50,6200)]
start=8000000
wk={(r['group'],int(r['id']),r['period']):r for r in read('week_reference/Tracks.csv')}
mem={(r['basket'],int(r['rule']),r['period']):r for r in read('five_memory/Comparison.csv')}
anchors=read('week_reference/Anchors.json')
screen=read('week_reference/Screen.json')
coverage=read('five_memory/Coverage.json')['paths']
bounds=read('skip_ceiling/Bounds.json')
turn=read('turnover_question/Results.json')['paths']
effects=read('turnover_question/Effects.json')['pairs']
rankings=read('turnover_question/Rankings.jsonl')
assert len(wk)==len(mem)==len(bounds)==len(screen)==48
week={}
for g,source in anchors.items():
    for d in source['days']:
        day=d['day']
        assert day%86400==0 and d['first']==day-168*3600 and d['last']==day-3600
        assert d['missing']==0 and d['rise']==(d['close']>d['open'])
        week[g,day]=d['close']>d['open']
ratios={}
memory={}
observations=Counter()
for group,num in product(('majors','solana'),range(1,13)):
    history=defaultdict(list)
    for phase in ('explore','validation','later'):
        key=f'{group}/{num:02}/{phase}'
        for e in coverage[key]['events']:
            stake=e['size']
            prev=history[stake][-5:]
            assert all(p['decision']<e['decision'] for p in prev)
            if len(prev)<5:gate='cold'
            elif any(p['closed'] is None or p['closed']>=e['decision'] for p in prev):gate='unavailable'
            else:gate='skip' if sum(p['net'] for p in prev)<0 else 'keep'
            assert gate==e['gate'],(key,e,gate)
            memory[group,num,e['decision']]=gate
            history[stake].append(e)
            if e['net'] is not None:
                assert profit(stake,e['ratio'],0)==e['net']
                ratios[e['decision'],e['symbol'],e['closed']]=e['ratio']
            observations['paper_decisions_including_exploration']+=1

def replay(selected,index):
    balance=start
    gains=[]
    reason='complete'
    for tr in selected:
        if tr[2]+2*rates[index][1]>min(balance//10,820000):
            reason='capacity'
            break
        if tr[3]=='canceled':continue
        if tr[3]=='unresolved':
            reason='unknown'
            break
        gains.append(tr[5+index])
        balance+=gains[-1]
    best=max(gains,default=0)
    return dict(status=reason,sales=len(gains),wins=sum(x>0 for x in gains),closed_net=sum(gains),
        ending=balance if reason=='complete' else None,without_best_positive=sum(gains)-max(best,0),
        without_highest=sum(gains)-best if gains else None)

def challenge(values):
    # Start from keeping every sale. Exhaust every possible removal count in ascending-loss order.
    q=sorted(values)
    n=len(q)
    totals={n-j:sum(q)-removed for j,removed in enumerate(accumulate(q,initial=0))}
    positive=max((k for k,v in totals.items() if v>0),default=0)
    target=max(((v,-k) for k,v in totals.items() if k>=100),default=None)
    best=target[0] if target else None
    count=-target[1] if target else None
    gain=max(0,q[-1]) if target else None
    return dict(all_net=sum(q),wins=sum(x>0 for x in q),flat=q.count(0),losses=sum(x<0 for x in q),
         count_shortfall=max(0,100-n),maximum_profitable_count=positive,
         minimum_losses_removed=n-positive if positive else None,
         minimum_removed_at_100=n-positive if positive>=100 else None,
         profitable_count_shortfall=max(0,100-positive),best_count=count,best_net=best,best_gain=gain,
         strict_shortfall=max(0,1-best) if target else None,without_best=best-gain if target else None,
         remaining_count=count-int(gain>0) if target else None)
def expectation(groups):
    value=F()
    mixed=0
    for entries in groups.values():
        keep=sum(on for on,net in entries)
        mixed+=int(0<keep<len(entries))
        value+=F(keep*sum(net for on,net in entries),len(entries))
    return value,mixed

out={}
for group,num,phase in sorted(wk):
    key=f'{group}|{num}|{phase}'
    w=wk[group,num,phase]
    m=mem[group,num,phase]
    b=bounds[key]
    c=coverage[f'{group}/{num:02}/{phase}']
    assert w['rule']==m['name']==c['label']
    assert w['reference']==anchors[group]['reference']
    rows=b['rows']
    rising=[]
    lastfive=[]
    matched=defaultdict(list)
    choices=defaultdict(list)
    forced=F()
    forced_count=0
    gates=Counter()
    for r,e,s in zip(rows,c['events'],screen[key]['events'],strict=True):
        t,symbol,p,action,when,n0,n1=r
        assert p==620000
        assert [t,symbol,p,when,n0]==[e['decision'],e['symbol'],e['size'],e['observed'],e['net']]
        assert action=={'no_entry':'canceled','unpriced':'unresolved'}.get(e['kind'],e['kind'])
        rise=week[group,t-t%86400]
        gate=memory[group,num,t]
        gates[gate]+=1
        if rise:rising.append(r)
        if gate!='skip':lastfive.append(r)
        assert s==[t,symbol,p,'closed' if n0 is not None else action,rise]
        observations['scheduled']+=1
        if n0 is None:
            observations[action]+=1
            assert n1 is None
            continue
        observations['closed']+=1
        assert [n0,n1]==[profit(p,e['ratio'],i) for i in (0,1)]
        matched[datetime.fromtimestamp(t,UTC).strftime('%Y-%m'),symbol,p].append((rise,n0))
        if gate in ('cold','unavailable'):
            forced+=n0
            forced_count+=1
        else:choices[p].append((gate=='keep',n0))
    canceled=sum(r[3]=='canceled' for r in rows)
    unpriced=sum(r[3]=='unresolved' for r in rows)
    closed=len(rows)-canceled-unpriced
    strict=not (canceled or unpriced)
    first=next((i for i,r in enumerate(rows) if r[5] is None),len(rows))
    match(b,scheduled=len(rows),closed=closed,canceled=canceled,unresolved=unpriced,prefix=first,
        first_gap=rows[first][0] if first<len(rows) else None,status='COMPLETE' if strict else 'UNRESOLVED')
    match(w,original_sales=str(closed),original_canceled=str(canceled),original_unresolved=str(unpriced),
        comparison_complete=str(strict),final_pass='False')
    match(m,baseline_closes=str(closed),canceled_opens=str(canceled),unknown_exits=str(unpriced),
        comparable=str(not unpriced),skipped=str(gates['skip']),cold=str(gates['cold']),
        unavailable=str(gates['unavailable']),fully_qualified='False')
    exw,wmix=expectation(matched)
    exm,mmix=expectation(choices)
    exm+=forced
    near(w['matched_expected_usd'],exw,1000000)
    near(m['equal_count_net_expectation'],None if unpriced else exm)
    assert amount(w['sol_net_usd'])==int(m['sol_net'])==c['sol']
    match(w,groups=str(len(matched)),mixed_groups=str(wmix))
    info=out[key]=dict(label=w['rule'],fixed_ticket=620000,strict=strict,scheduled=len(rows),closed=closed,
        canceled=canceled,unpriced=unpriced,prefix_before_gap=first,weekly_comparable=strict,
        memory_comparable=not unpriced,matched_weekly_closed_only=pair(exw),weekly_mixed_groups=wmix,
        memory_expectation=None if unpriced else pair(exm),memory_mixed_groups=mmix,mandatory_sales=forced_count,
        reference=w['reference'],turnover=None)
    for i,level in enumerate(('standard','higher')):
        full=replay(rows,i)
        weekly=replay(rising,i)
        five=replay(lastfive,i)
        hindsight=challenge([r[5+i] for r in rows]) if strict else None
        assert b[level]==hindsight,(key,level,b[level],hindsight)
        if i==0:
            match(w,funded_sales=str(weekly['sales']),wins=str(weekly['wins']),
                stops=str(sum(r[3]=='stop' for r in rising)),
                standard_status='priced' if weekly['status']=='complete' else 'unresolved')
            assert amount(w['original_net_usd'])==(None if unpriced else full['closed_net'])
            assert amount(w['filtered_net_usd'])==(weekly['closed_net'] if weekly['status']=='complete' else None)
            assert amount(w['without_best_sale_usd'])==(weekly['without_best_positive'] if weekly['status']=='complete' else None)
            match(m,baseline_prefix_net=str(full['closed_net']),filtered_prefix_net=str(five['closed_net']),
                filtered_closes=str(five['sales']),filtered_minus_best_positive=str(five['without_best_positive']),
                filtered_minus_highest_sale='' if five['without_highest'] is None else str(five['without_highest']))
            near(m['activity_effect'],None if unpriced else exm-full['closed_net'])
            near(m['selection_effect'],None if unpriced else five['closed_net']-exm)
        else:
            match(w,stress_status='priced' if weekly['status']=='complete' else 'unresolved')
            assert amount(w['stress_net_usd'])==(weekly['closed_net'] if weekly['status']=='complete' else None)
            match(m,stress_original_prefix_net=str(full['closed_net']),stress_original_status=full['status'],
                stress_filtered_prefix_net=str(five['closed_net']),stress_filtered_status=five['status'])
        info[level]=dict(original=full,week=weekly,five=five,upper=hindsight,sol=c['stress_sol' if i else 'sol'],
             paired_five_valid=not unpriced and full['status']==five['status']=='complete')
    if num==1:info['turnover']={}

# A turnover veto frees future slots. Challenge the independently changing accounts on their own rows.
weak={(g,t):4*rank[0][2]<rank[0][3] for g,t,_,rank in rankings if rank}
for key,pairinfo in effects.items():
    group,phase,rate=key.split('/')
    i=int(rate=='stress')
    level=('standard','higher')[i]
    cal=out[group+'|1|'+phase]
    result=cal['turnover'][level]={}
    bp,fee=rates[i]
    for arm in ('base','challenge'):
        book=turn[key+'/'+arm]
        assert (book['bps'],book['fee'])==(bp,fee)
        running=start
        moves=[]
        previous=-1
        stops=0
        for t,s,entry,close,why,stake,ratio,pnl,cash in book['trades']:
            assert previous<t and entry==t+3600 and entry<=close
            previous=close
            assert stake==min(620000,(min(820000,running//10)-2*fee)//10000*10000)
            assert arm=='base' or not weak[group,t]
            precise=ratios.get((t,s,close),ratio)
            assert round(precise,12)==ratio
            assert profit(stake,precise,i)==pnl,(key,t,pnl,profit(stake,precise,i))
            running+=pnl
            assert running==cash
            moves.append(pnl)
            stops+=int(why=='stop')
            observations['turnover_sales_across_scenarios']+=1
        for t,action in book['actions'].items():
            if action=='veto':assert arm=='challenge' and weak[group,int(t)]
        gap=book['unresolved']
        debit=(gap['size']+fee) if gap else 0
        net=sum(moves)
        gross=sum(book['gross_by_sale'])
        info=dict(n=len(moves),wins=sum(x>0 for x in moves),closed_net=net,net=None if gap else net,
             fixed=2*fee*len(moves),fees=gross-net,gross=gross,free_cash=running-debit,
             final_without_best=None if gap else net-max(moves),unsettled_buy_debit=debit,
             hold_sol=cal[level]['sol'],vetoes=sum(a=='veto' for a in book['actions'].values()))
        match(pairinfo[arm],**info)
        result[arm]=dict(**info,stops=stops,ending=None if gap else running)
    a,z=result['base'],result['challenge']
    change=z['closed_net']-a['closed_net']
    saved=a['fees']-z['fees']
    match(pairinfo['closed_comparison'],cost_saved=saved,net_change=change,price_change=change-saved)
    label='unresolved' if a['net'] is None or z['net'] is None else 'under_100' if min(a['n'],z['n'])<100 else 'sufficient'
    match(pairinfo,eligibility=label,full_net_difference=None if label=='unresolved' else change)
    result.update(eligibility=label,closed_change=change,closed_saved=saved,closed_price_change=change-saved)

assert observations==Counter(paper_decisions_including_exploration=6107,scheduled=3316,closed=3309,
                        canceled=2,unresolved=5,turnover_sales_across_scenarios=1708)
report=dict(units='microdollar changes except ending balances and free cash. Exact fractions are [numerator, denominator].',
    warning='Excluded records retain diagnostic closed sums. No strict result on any canceled or unresolved calendar.',
    rates_per_side=dict(standard=dict(bps=20,fixed=3100),higher=dict(bps=50,fixed=6200)),
    start=start,observations=observations,hashes=hashes,calendars=out)
target=here/'Expectations-v1.json'
if not target.exists():
    with target.open('x',encoding='utf-8') as f:json.dump(report,f,indent=2)
assert json.loads(target.read_text(encoding='utf-8'))==report
print(len(out),'calendars',observations)
