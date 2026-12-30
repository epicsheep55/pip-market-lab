"""Fixed public route choice. All amounts are in whole micro-USDC, lamports, token atoms or exact fractions."""
from fractions import Fraction as F
import interior
TICKETS=(820000,420000,620000)
SETUPS=('fresh','wrapped','existing')
PATHS=('direct','bridge')
RULES=('tokens','cash')
ASSETS=('JUP','RAY','PYTH')
COST=50000
WORST=5000000
MINIMUM=420000
LIMIT=820000

def require(c,note='order test'):
    if not c:raise ValueError(note)
def fee(n,price):
    require(type(n)is int and n>=0 and type(price)is F and price>0,'network cost')
    return n*price/1000
def price(bank):
    if bank['clock']is None or bank['bank']is None:return None
    p=bank['pools']['WSOL-USDC']
    if p['ok']is not True:return None
    try:interior.shape(p)
    except interior.Refuse:return None
    require({p['t0'],p['t1']}=={'USDC','WSOL'},'mark')
    ratio=F(p['sqrt'],interior.Q)**2
    return 1000*(ratio if p['t0']=='WSOL'else 1/ratio)
def allocation(ticket,mark,storage):
    require(type(ticket)is int and ticket in TICKETS,'target')
    require(type(storage)is int and 100000<=storage<=2500000,'size')
    if mark is None:return None
    initial=LIMIT-fee(WORST+COST,mark)
    if initial<MINIMUM:return None
    if initial>=ticket:return ticket
    new=min(ticket,(LIMIT-fee(2*storage+COST,mark))//1)
    require(MINIMUM<=new<=ticket)
    return new
def count_accounts(state,path):
    require(state in SETUPS and path in PATHS)
    return int(state!='existing')+int(state=='fresh'and path=='bridge')
def stress(n):
    require(type(n)is int and 0<n<2**64,'number of atoms')
    return n*9925//10000
def blocked(stage,path):
    return dict(ok=False,stage=stage,reason=path['reason'],pool=path['pool'])
def signal(bank,asset,style,principal):
    require(asset in ASSETS and style in PATHS and type(principal)is int and MINIMUM<=principal<=LIMIT)
    a=interior.path(bank,asset,style,amount=principal)
    if not a['available']:return blocked('purchase',a)
    received=a['atoms'];reduced=stress(received)
    if not reduced:return dict(ok=False,stage='purchase minimum',reason='rounded to zero')
    b=interior.path(bank,asset,style,True,received)
    if not b['available']:return blocked('immediate sale',b)
    c=interior.path(bank,asset,style,True,reduced)
    if not c['available']:return blocked('reduced sale',c)
    require(c['atoms']<=b['atoms']<principal,'self cross or ordering')
    mark=F(a['reference'])
    require(interior.SPLD[asset]==6 and mark>0,'micro units')
    return dict(ok=True,quantity=received,reduced=reduced,immediate=b['atoms'],reduced_sale=c['atoms'],
      minimum=stress(c['atoms']),spot=str(mark),drag=[a['drag_bps'],b['drag_bps'],c['drag_bps']])
def checks(signal,principal,mark,hold):
    if not signal['ok']:return signal.copy()
    one=fee(COST,mark)
    rounded=-(-one//100)*100
    d=fee(hold,mark)
    sale=signal['minimum']
    debit=principal+one+d
    cap=F(97,100)*principal
    valued=signal['reduced']*F(signal['spot'])
    optimistic=min(valued,cap,sale)-one
    checks={
       'impact':max(map(F,signal['drag']))<=100,
       'budget':debit<=LIMIT and principal<=7667100,
       'reserve':10000000-COST-hold>=1150000,
       'rounded':20*(sale-2*rounded)>=19*principal,
       'exact':20*(sale-2*one)>=19*principal,
       'stop':20*optimistic>17*debit}
    return dict(signal,hold=hold,deposit=str(d),opening=str(debit),
        fee=str(one),rounded=rounded,net_now=str(sale-principal-2*one-d),best_exit=str(optimistic),
        passed=all(checks.values()),tests=checks)
def pick(paths):
    require(set(paths)==set(PATHS))
    if not all(path['ok']for path in paths.values()):return None
    direct,via=(paths[path]for path in PATHS)
    return {'tokens':'bridge'if via['quantity']>direct['quantity']else 'direct',
            'cash':'bridge'if F(via['net_now'])>F(direct['net_now'])else 'direct'}
def decisions(bank,storage):
    mark=price(bank)
    rows=[]
    for ticket in TICKETS:
        principal=allocation(ticket,mark,storage)
        for asset in ASSETS:
            market={}if principal is None else {
                name:signal(bank,asset,name,principal)for name in PATHS}
            for state in SETUPS:
                paths={name:checks(s,principal,mark,storage*count_accounts(state,name))
                       for name,s in market.items()}
                reason='missing SOL mark'if mark is None else 'reserve exceeds cap' if principal is None else None
                chosen=pick(paths)if paths else None
                rows.append(dict(plan=ticket,asset=asset,accounts=state,principal=principal,
                      issue=reason,paths=paths,selected=chosen))
    require(len(rows)==27)
    return dict(slot=bank['slot'],clock=bank['clock'],bank=bank['bank'],
                mark=str(mark)if mark is not None else None,storage=storage,rows=rows)
