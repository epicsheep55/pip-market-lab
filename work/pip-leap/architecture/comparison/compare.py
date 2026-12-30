"""Prespecified matched comparisons. Reads only the sealed local research snapshots."""
from sample import *
from collections import defaultdict
from decimal import Decimal as D
from statistics import mean
from dataclasses import dataclass
import csv
ONE=D('1');TICKET=D('.82')
ARM_KEYS=('10vs9','10vs9Nearest','11vs9','12vs9','rank','multiRank','random','clearedMean','cash','score10','score11','score12')
DRAW='Pip-D26-three-colors-70931'
def number_ok(row):
    return (type(row)is dict and all(number(row.get(k))for k in ('ask','bid','volume','at','valid_until'))and
            0<row['bid']<row['ask']and row['volume']>0 and row['at']<=row['valid_until']<=row['at']+120.00001
            and row['quote']in ('USDC','USDT')and row['symbol']==row['base']+row['quote']
            and 1<=len(row['base'])<=32 and row['base'].isalnum()and row['base']!=row['quote']
            and (row['min_order']is None or (number(row['min_order'])and row['min_order']>0)))
def panel(row):
    vs=row['votes']
    require(isinstance(vs,list)and len(vs)==len(ROLES))
    by={v['agent']:v['vote']for v in vs}
    require(set(by)==set(ROLES)and set(by.values())<={'YES','NO','WAIT'})
    ok=sum(v=='YES'for v in by.values());wait=sum(v=='WAIT'for v in by.values())
    require(type(row['yes'])is type(row['waiting'])is int and ok==row['yes']and wait==row['waiting'])
    central=by['MARKET_RISK']==by['LIQUIDITY_DATA']=='YES'
    require(isinstance(row['vetoes'],list))
    clear=not wait and central and not row['vetoes']
    require(row['passed']is(clear and ok>=10))
    return 'clear'if clear else 'pending' if wait else 'veto'
def candidates(obj,team,cutoff,later=False):
    reject=Counter();seen=set();eligible={}
    if obj['state']!='ready':return eligible,{'missing_packet':1}
    asof=obj['packet']['as_of'];recv=obj['received']
    selected=next(t for t in obj['packet']['teams'] if t['key']==team)
    if (selected['faults']or selected.get('error')or selected['count']!=len(selected['rows'])or
          selected['rounds']!=obj['packet']['cycle']):return eligible,{'team_error':1}
    try:
        for row in selected['rows']:
            require(number_ok(row)and row['team']==team)
            if row['base']in seen:return {},{'ambiguous':1}
            seen.add(row['base'])
            e=recv if later else cutoff
            if not(row['at']<=asof<=recv and row['at']<=e<=row['valid_until']and 0<=e-row['at']<=120):
                reject['age']+=1;continue
            if later:
                if not in_window(row['at'],cutoff,'later'):reject['outside_followup']+=1;continue
            else:
                state=panel(row)
                if state!='clear':reject[state]+=1;continue
            eligible[row['symbol']]=row
    except (AttributeError,KeyError,ValueError,TypeError,OverflowError):
        return {},{'invalid':1}
    return eligible,dict(reject)
def order(row):return -row['yes'],-row['volume'],row['symbol']
def lottery(i,team,quote,subset):
    choices=sorted(subset,key=lambda x:x['symbol'])
    require(choices)
    seed=f'{DRAW}.{i}.{team}.{quote}'.encode()
    return choices[int(dig(seed),16)%len(choices)]
def choices(i,team,items):
    roster=sorted(items.values(),key=order)
    winners=[x for x in roster if x['yes']>=10]
    for count in (10,11,12):
        a=next((r for r in winners if r['yes']==count),None)
        if a is None:continue
        nines=[r for r in roster if r['quote']==a['quote']and r['yes']==9]
        yield 'score'+str(count),a,[]
        yield str(count)+'vs9',a,nines[:1]if nines else None
        if count==10:
            def distance(x):
                ratio=D(str(x['volume']))/D(str(a['volume']))
                return (max(ratio,1/ratio),x['symbol'])
            yield '10vs9Nearest',a,[min(nines,key=distance)] if nines else None
    if winners:
        a=winners[0];q=a['quote'];allq=[r for r in roster if r['quote']==q]
        passed=[x for x in allq if x['yes']>=10]
        yield 'cash',a,[]
        yield 'rank',a,passed
        if len(passed)>1:yield 'multiRank',a,passed
        yield 'random',a,[lottery(i,team,q,allq)]
        yield 'clearedMean',a,allq
def money(x):return D(str(x))
def outcome(x,y):
    entry=money(x['ask']);bid=money(x['bid']);sale=money(y['bid'])
    ratio=sale/entry
    return dict(gross=(ratio-1)*100,net=(D('.998')*ratio-1)*100,stress=(D('.995')*ratio-1)*100,drift=(sale/bid-1)*100)
def gates(row):
    minimum=row['min_order']
    if minimum is None:return 'unknown','unknown'
    return ('possible'if money(minimum)<=TICKET else 'too_high',
            'possible'if money(minimum)<=TICKET*D('.85')*D('.998') else 'too_high')
def compare(i,team,arm,x,controls,marks):
    s=x['symbol'];cq=controls or []
    require(arm in ARM_KEYS and all(y['team']==team and y['quote']==x['quote'] for y in cq))
    g1,g2=gates(x);out=marks.get(s)
    details=dict(slot=i,cutoff=stamp(at(i)),category=team,comparison=arm,asset=s,yes=x['yes'],quote=x['quote'],
       at=x['at'],volume=x['volume'],ask=x['ask'],bid=x['bid'],minimum=x['min_order'],entry_gate=g1,resale_gate=g2,
       later_at=out['at']if out is not None else None,later_bid=out['bid']if out is not None else None,
       peers=' '.join(y['symbol']for y in cq),count=len(cq),self_draw=arm=='random'and bool(cq)and s==cq[0]['symbol'])
    miss=[r['symbol']for r in cq if r['symbol']not in marks]
    state=('no_peer'if controls is None else 'missing_both'if not out and miss else 'missing_leader'if not out else 'missing_peer'if miss else 'priced')
    focal=outcome(x,out)if out else None
    controls_priced=[outcome(y,marks[y['symbol']])for y in cq]if not miss else []
    for k in ('net','gross','drift','stress'):
        a=focal[k]if focal else None
        b=None if miss or controls is None else mean(v[k]for v in controls_priced)if controls_priced else D(0)
        diff=a-b if state=='priced'else None
        details[k]=round(float(diff),12)if diff is not None else None
        if k=='net':
            details['focal_net']=round(float(a),12)if a is not None else None
            details['reference_net']=round(float(b),12)if b is not None else None
    details['status']=state;details['absent_peers']=' '.join(miss)
    return details
def run_slot(i,before,after):
    rows=[];trace=[];eligible=[]
    for team in TEAMS:
        pool,e=candidates(before,team,at(i))
        marked,f=candidates(after,team,at(i),True)
        cases=list(choices(i,team,pool))
        for a,x,c in cases:rows.append(compare(i,team,a,x,c,marked))
        trace.append(dict(slot=i,team=team,cleared=len(pool),passing=sum(x['passed']for x in pool.values()),
             nines=sum(x['yes']==9 for x in pool.values()),marks=len(marked),entry_exclusions=dump(e).decode(),later_exclusions=dump(f).decode()))
        for s,r in pool.items():
            m=marked.get(s)
            eligible.append(dict(slot=i,team=team,symbol=s,quote=r['quote'],yes=r['yes'],passed=r['passed'],stamp=r['at'],bid=r['bid'],ask=r['ask'],
                minimum=r['min_order'],volume=r['volume'],valid_until=r['valid_until'],later_bid=m['bid']if m else None,
                later_at=m['at']if m else None,roles=' '.join(k['agent'] for k in r['votes']if k['vote']=='YES')))
    return rows,trace,eligible
def export_csv(rows):
    if not rows:return b''
    buf=io.StringIO(newline='')
    w=csv.DictWriter(buf,fieldnames=list(rows[0]),lineterminator='\n')
    w.writeheader();w.writerows(rows)
    return buf.getvalue().encode()
def evidence(n):
    require(0<n<=SLOTS)
    ledger=[];trace=[];eligible=[];records=[]
    seal=safety()
    for i in range(n):
        proofs=[read(i,kind,seal)for kind in TYPES]
        rows,why,qualified=run_slot(i,*proofs)
        ledger.extend(rows);trace.extend(why);eligible.extend(qualified)
        for phase,obs in zip(TYPES,proofs):
            p=obs.get('packet',{})
            records.append(dict(slot=i,phase=phase,status=obs['state'],reason=obs.get('cause'),cutoff=stamp(at(i)),read=obs.get('received'),
                 at=p.get('as_of'),cycle=p.get('cycle'),coins=p.get('coins'),sha256=dig(file(i,phase).read_bytes())))
    return ledger,trace,eligible,records
if __name__=='__main__':
    # Static pre-study data to test selection and pairing only.
    root=BASE.parents[2]/'pip-market-qa'
    early=uns((root/'sample-14.json').read_bytes())
    ob={'state':'ready','packet':early,'received':early['as_of']}
    print([(k,len(candidates(ob,k,early['as_of'])[0]))for k in TEAMS])
