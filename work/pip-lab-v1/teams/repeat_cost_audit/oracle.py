"""Independent PIP-90 reference using exact rational dollars. No files or services."""
from collections import Counter, namedtuple
from fractions import Fraction as Q
from functools import lru_cache
from itertools import product

ASSETS=('JUP','RAY','PYTH')
GROUPS=('three',)+ASSETS
CASES=('reference','low','high','stress')
POLICIES=('once','existing','always')
SCALE=10**11
START=Q(8)
TICKET=Q(31,50)
DEPOSIT=Q(754475,10**9)*Q(6129,100)
Opening=namedtuple('Opening','asset stamp lot now')
Entry=namedtuple('Entry','quote price expense deposit score')
Schedule=namedtuple('Schedule','fee conversion')


def ensure(v,label):
    if not v:
        raise ValueError('PIP-90 '+label)


def units(amount):
    if amount is None:
        return None
    scaled=amount*SCALE
    ensure(scaled.denominator==1,'precision')
    return scaled.numerator


@lru_cache(maxsize=4)
def schedule(case):
    ensure(case in CASES,'case')
    lamports={'reference':50000,'low':5000,'high':100000,'stress':100000}[case]
    value=Q(199,200) if case=='stress' else Q(1)
    return Schedule(Q(lamports,10**9)*Q(6129,100),value/10**6)


def compatible(row,amount):
    if row is None:
        return 'missing'
    if not isinstance(row,dict) or row.get('status')!='ok':
        return 'failed'
    if row.get('path')!='direct':
        return 'route'
    if not all(type(row.get(k)) is int and 0<row[k]<2**64 for k in
               ('in_qty','minimum','expected','sent','got','server')):
        return 'fields'
    if row['in_qty']!=amount:
        return 'quantity'
    if not (400*row['minimum']<=397*row['expected']<400*(row['minimum']+1)):
        return 'minimum'
    server=row['server']
    if (server%1000 or server<row['sent']-5000 or not -1000<=row['got']-server<=8000
            or not 0<=row['got']-row['sent']<=5500):
        return 'clock'
    return None


def opening(asset,row):
    buy=row['buy']
    problem=compatible(buy,620000)
    if problem:
        return 'buy_'+problem,None
    probe=row['immediate']
    problem=compatible(probe,buy['minimum'])
    if problem:
        return 'immediate_'+problem,None
    if not 0<=probe['got']-buy['got']<=20000:
        return 'immediate_clock',None
    return 'compatible',Opening(asset,buy['got'],buy['minimum'],probe['minimum'])


def sale(anchor,row):
    later=row['later']
    issue=compatible(later,anchor.lot)
    if issue:
        return issue,None
    if not 3510000<=later['got']-anchor.stamp<=3690000:
        return 'clock',None
    return 'priced',later['minimum']


def price_opening(anchor,case,policy,previous,cash):
    s=schedule(case)
    deposit=DEPOSIT if policy=='always' or (policy=='once' and anchor.asset not in previous) else Q(0)
    cost=TICKET+deposit+s.fee
    gross=anchor.now*s.conversion
    mark=min(Q(97,100)*TICKET,gross)-s.fee
    rules=dict(reverse95=(gross-2*s.fee)/TICKET>=Q(19,20),opening85=mark/cost>Q(17,20),
               cap=cost<=Q(4,5),fraction=10*cost<=cash,available=cost<=cash)
    return Entry(anchor,s,cost,deposit,gross-s.fee-cost),tuple(k for k,v in rules.items() if not v)


def choose(block,group,case,policy,previous,cash,forced):
    candidates=[]
    reasons=Counter()
    checks=Counter()
    for asset in (ASSETS if group=='three' else (group,)):
        code,anchor=opening(asset,block[asset])
        if anchor is None:
            reasons[code]+=1
            continue
        entry,fail=price_opening(anchor,case,policy,previous,cash)
        checks.update(fail)
        reasons[fail[0] if fail else 'eligible']+=1
        if (forced is False and not fail) or (forced is not False and asset==forced):
            candidates.append((entry,fail))
    # Only the opening evidence for every member of the group has been used.
    if forced is not False:
        ensure(len(candidates)==int(forced is not None),'unavailable forced choice')
    picked=max(candidates,key=lambda pair:(pair[0].score,-ASSETS.index(pair[0].quote.asset)),default=(None,()))
    return picked,reasons,checks


def hold(first,final_block):
    if first is None:
        return None,'no_entry'
    row=final_block[first.quote.asset]
    code,anchor=opening(first.quote.asset,row)
    if anchor is None:
        return None,'final_'+code
    if first.quote.lot!=anchor.lot:
        return None,'changed_lot'
    status,value=sale(anchor,row)
    if value is None:
        return None,'final_later_'+status
    return START-first.expense+value*first.price.conversion-first.price.fee,'priced'


def play(blocks,group,case,policy,sequence=None):
    ensure(group in GROUPS and case in CASES and policy in POLICIES,'parameters')
    ensure(type(blocks) is list and len(blocks) in (5,10),'period count')
    if sequence is not None:
        ensure(type(sequence) is list and len(sequence)==len(blocks) and
               all(x is None or x in ASSETS for x in sequence),'paired choices')
    cash=prior=START
    fees=tickets=locked=proceeds=best=Q(0)
    chosen,halves,failed=[],[],[]
    first=None
    acquired=set()
    bought=sold=frozen=0
    unresolved=False
    reasons,checks,sales=Counter(),Counter(),Counter()
    for i,block in enumerate(blocks):
        if unresolved:
            frozen+=1
            chosen.append(None)
            ensure(sequence is None or sequence[i] is None,'post-freeze choice')
        else:
            forced=False if sequence is None else sequence[i]
            (order,fail),why,flags=choose(block,group,case,policy,acquired,cash,forced)
            reasons.update(why)
            checks.update(flags)
            chosen.append(order.quote.asset if order else None)
            if order:
                if fail:
                    ensure(sequence is not None,'rejected order')
                    failed.append(dict(block=i,conditions=list(fail)))
                if first is None:
                    first=order
                acquired.add(order.quote.asset)
                bought+=1
                tickets+=TICKET
                locked+=order.deposit
                fees+=order.price.fee
                cash-=order.expense
                # The first access to the chosen later quote follows the irreversible accounting step.
                state,recovery=sale(order.quote,block[order.quote.asset])
                sales[state]+=1
                if recovery is None:
                    unresolved=True
                else:
                    sold+=1
                    gross=recovery*order.price.conversion
                    fees+=order.price.fee
                    cash+=gross-order.price.fee
                    proceeds+=gross
                    best=max(best,gross-TICKET)
            ensure(cash==START+proceeds-locked-tickets-fees,'cash identity')
        if (i+1)%5==0:
            halves.append(None if unresolved else units(cash-prior))
            prior=cash
    ensure(bought-sold==int(unresolved),'position count')
    held,reason=hold(first,blocks[-1])
    net=cash-START
    core=dict(closing=None if unresolved else units(cash),cash=units(cash),net=None if unresolved else units(net),
              hold=units(held),without_best=None if unresolved else units(net-best),fees=units(fees),
              principal=units(tickets),deposits=units(locked),sales=units(proceeds),bought=bought,sold=sold,
              reuses=bought-len(acquired),frozen=frozen,selected=chosen,halves=halves)
    ensure(unresolved or sum(halves)==units(net),'half reconciliation')
    return dict(core=core,entry_first_failure=dict(reasons),threshold_failures=dict(checks),
                sales_states=dict(sales),hold_status=reason,failed_forced=failed,
                forced_eligible=None if sequence is None else not failed,
                completed_before_setup=None if unresolved else units(net+locked),
                largest_gross_edge=units(best),cash_control=units(START))


def simulate(blocks,group,case,policy):
    return play(blocks,group,case,policy)['core']


def paired(blocks,group,case):
    primary=simulate(blocks,group,case,'once')
    results={k:play(blocks,group,case,k,primary['selected']) for k in POLICIES}
    ensure(primary==results['once']['core'] and results['once']['forced_eligible'],'paired once')
    ensure(results['existing']['forced_eligible'],'waiving deposits cannot block a prior choice')
    return results


def all_accounts(blocks):
    return {(group,case,policy):simulate(blocks,group,case,policy)
            for group,case,policy in product(GROUPS,CASES,POLICIES)}


def equal(a,b):
    ensure(type(a) is type(b),'field type')
    if type(a) is dict:
        ensure(a.keys()==b.keys(),'keys')
        return sum(equal(a[k],b[k]) for k in a)
    if type(a) is list:
        ensure(len(a)==len(b),'length')
        return sum(equal(x,y) for x,y in zip(a,b))
    ensure(a==b,'field value')
    return 1


def verify(blocks,calculator):
    """Compare a supplied simulation callable after first computing every independent account."""
    expected=all_accounts(blocks)
    count=0
    for spec,values in expected.items():
        reported=calculator(blocks,*spec)
        ensure(type(reported) is dict and values.keys()<=reported.keys(),'account schema')
        count+=equal(values,{key:reported[key] for key in values})
    return dict(accounts=len(expected),fields=count,blocks=len(blocks))
