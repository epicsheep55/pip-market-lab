"""One-pass comparison on already validated quote rows. No account or service access."""
from collections import Counter
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
PARENT=HERE.parent/'direct_hour'
sys.path.insert(0,str(PARENT))
from prices import INPUT,DEPOSIT,SCENARIOS,USD,BASE,ASSETS,measure,bounds,must
TICK=6129
START=8*USD
GROUPS=('three',)+ASSETS[:3]
POLICIES=('once','existing','always')
assert ASSETS==('JUP','RAY','PYTH','WSOL')and BASE==62*10**9 and START==800000000000
assert DEPOSIT==754475 and INPUT==620000

def entry(x,used,case,policy,cash):
    """No later price is accepted by this function."""
    first,now=x
    status=measure(first,now,None)
    if status!='later_missing':return 'missing_pair',None
    if first['path']!='direct':return 'other_route',None
    fresh=policy=='always'or(policy=='once'and not used)
    deposit=int(fresh)*DEPOSIT*TICK
    fee=SCENARIOS[case][0]*TICK
    spent=BASE+deposit+fee
    lo=now['minimum']
    data=bounds(lo,lo,case,int(fresh))
    if not data['cap80']or spent>cash or 10*spent>cash:return 'size',None
    if not data['floor95']:return 'floor',None
    if not data['opening85']:return 'opening',None
    return 'ready',dict(debit=spent,fee=fee,deposit=deposit,initial=data['initial'],units=first['minimum'])

def opening(block,used,case,policy,cash,group):
    labels=ASSETS[:3]if group=='three'else(group,)
    options={};states={}
    for k in labels:
        status,info=entry((block[k]['buy'],block[k]['immediate']),k in used,case,policy,cash)
        states[k]=status
        if info is not None:options[k]=info
    # Earliest group member wins exact ties. Dict iteration preserves that order.
    best=max(options,key=lambda k:options[k]['initial'])if options else None
    return best,options,states

def finish(x,quantity,case):
    if measure(x['buy'],x['immediate'],x['later'])!='direct':return None
    if x['later']['in_qty']!=quantity:return None
    return x['later']['minimum']*SCENARIOS[case][1]*100

def simulate(blocks,group,case,policy,*,fixed=None):
    must(len(blocks)in(5,10)and group in GROUPS and case in SCENARIOS and policy in POLICIES)
    must(fixed is None or(len(fixed)==len(blocks)and all(q is None or q in ASSETS[:3] for q in fixed)))
    counts=Counter()
    cash=START
    seen=set()
    selected=[];history=[];halves=[]
    gross=fees=principal=deposits=bought=sold=reuses=frozen=skips=best=0
    unresolved=False;held=None;fail=None
    for j,block in enumerate(blocks):
        if j%5==0:previous=cash
        if unresolved or fail is not None:
            selected.append(None);frozen+=1
            history.append(dict(block=j,outcome='frozen'))
        else:
            pick,options,checks=opening(block,seen,case,policy,cash,group)
            counts.update(checks.values())
            if fixed is not None:pick=fixed[j]
            if pick is None:
                selected.append(None)
                history.append(dict(block=j,outcome='no_purchase',checks=checks))
                skips+=1
            elif pick not in options:
                must(fixed is not None)
                fail=dict(block=j,asset=pick,reason=checks[pick])
                selected.append(None)
                history.append(dict(block=j,outcome='invalid_replay',checks=checks))
            else:
                selected.append(pick)
                choice=options[pick]
                if held is None:held=(pick,choice)
                reuses+=int(pick in seen)
                seen.add(pick)
                cash-=choice['debit']
                bought+=1;principal+=BASE
                fees+=choice['fee'];deposits+=choice['deposit']
                sale=finish(block[pick],choice['units'],case)
                if sale is None:
                    unresolved=True
                else:
                    fees+=choice['fee']
                    sold+=1;cash+=sale-choice['fee'];gross+=sale
                    best=max(best,sale-BASE)
                history.append(dict(block=j,outcome='unresolved'if unresolved else'priced',checks=checks,
                                    asset=pick,opening=choice,gross=sale,free=cash))
        if j%5==4:
            halves.append(None if unresolved or fail is not None else cash-previous)
    hold=None
    if held is not None:
        asset,opening_lot=held
        final=finish(blocks[-1][asset],opening_lot['units'],case)
        if final is not None:hold=START-opening_lot['debit']+final-opening_lot['fee']
    known=not unresolved and fail is None
    net=cash-START if known else None
    must(cash==START+gross-principal-fees-deposits and cash>=0)
    must(sold+int(unresolved)==bought==len(seen)+reuses)
    must(skips+bought+frozen+int(fail is not None)==len(blocks)==len(history)==len(selected))
    must(sum(counts.values())==(len(blocks)-frozen)*(3 if group=='three'else 1))
    must(not known or sum(halves)==net)
    must(known or halves[-1]is None)
    must(deposits==TICK*DEPOSIT*({'once':len(seen),'existing':0,'always':bought}[policy]))
    return dict(closing=cash if known else None,cash=cash,net=net,hold=hold,without_best=net-best if known else None,
                fees=fees,principal=principal,deposits=deposits,sales=gross,bought=bought,sold=sold,reuses=reuses,
                frozen=frozen,selected=selected,halves=halves,unresolved=unresolved,checks=dict(counts),
                paths=history,incompatible=fail,skips=skips,largest_gross_gain=best,
                before_deposits=net+deposits if known else None)

def result(blocks):
    plans={}
    for group in GROUPS:
        for case in SCENARIOS:
            accounts={p:simulate(blocks,group,case,p)for p in POLICIES}
            fixed={p:simulate(blocks,group,case,p,fixed=accounts['once']['selected'])for p in POLICIES}
            must(fixed['once']==accounts['once'])
            plans[group+'_'+case]=dict(competing=accounts,same_choices=fixed)
    return dict(plans=plans,blocks=len(blocks),starting=START,scale=USD,eligible_trades=0)
