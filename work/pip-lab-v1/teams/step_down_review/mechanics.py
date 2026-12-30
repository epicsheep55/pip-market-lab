"""Exact candidate, ticket, opening and liquidation logic for an isolated PIP-100 replay."""
UNIT=10**11
MICRO=100_000
HOUR=3600
STARTING_CASH=8*UNIT
REGULAR=62*(UNIT//100)
SMALL=42*(UNIT//100)
LIMIT=80*(UNIT//100)
SYMBOLS=('JUPUSDT','PYTHUSDT','RAYUSDT')
# At the fixed SOL price, each lamport costs exactly 6,129 ledger units.
FEE=50_000*6129
DEPOSIT=754_475*6129
TERMS={'standard':(50,FEE,DEPOSIT),'stress':(150,FEE,DEPOSIT),
       'existing':(50,FEE,0),'free':(0,0,0)}
RULES=('recovery','continuation')

def need(ok,reason='contract violation'):
    if not ok:raise ValueError(reason)
def quote(principal,fee_bp,x,y):
    """Mark at y per token after buying at x. Round only the final USD output."""
    need(principal in (REGULAR,SMALL) and x>0 and y>0)
    numerator=principal*(10000-fee_bp)**2*y
    return numerator//(10**8*x*MICRO)*MICRO

def gates(principal,cash,deposit,terms):
    bp,fee,_=terms
    debit=principal+deposit+fee
    back=quote(principal,bp,1,1)
    errors=[]
    if debit>LIMIT:errors.append('ticket')
    if debit>cash:errors.append('cash')
    if 10*debit>cash:errors.append('ten_percent')
    if (back-2*fee)*20<19*principal:errors.append('round_trip')
    if min(97*principal,100*back)-100*fee<=85*debit:errors.append('opening_stop')
    return tuple(errors)

def choice(cash,deposit,terms,adaptive):
    """An absent second set of tests is distinct from an empty passing set."""
    errors=gates(REGULAR,cash,deposit,terms)
    if not errors:return REGULAR,errors,None
    if adaptive and errors==('ten_percent',):
        second=gates(SMALL,cash,deposit,terms)
        return None if second else SMALL,errors,second
    return None,errors,None

def classify(grid,i):
    if i<25:return None
    previous=range(i-25,i)
    if any(grid.o[j]==0 for j in previous):return None
    hi=max(grid.h[j] for j in range(i-25,i-1))
    if grid.c[i-1]>hi:return 'continuation'
    lo=min(grid.l[j] for j in range(i-25,i-1))
    if grid.l[i-1]<lo and grid.c[i-1]>lo:return 'recovery'
    return None

def schedules(data,start,end):
    need(start%6==0 and end>start)
    for i in range(start,end,6):
        signals=[classify(data[s],i) for s in SYMBOLS]
        yield i,dict((rule,next((s for s,hit in zip(SYMBOLS,signals) if hit==rule),None))for rule in RULES)

def closure(grid,entry,p,setup,terms):
    """Return a scheduled hour, reason, modeled price, gross and triggering low.
    A missing hour terminates a path at its actual detection time.
    """
    x=grid.o[entry]
    bp,fee,_=terms
    debit=p+setup+fee
    need(x>0)
    due=entry+48
    floor=None
    for k in range(entry,due):
        if not grid.o[k]:return k,'held_missing',None,None,None
        low=grid.l[k]
        back=quote(p,bp,x,low)
        if (back-fee)*20<=17*debit:
            due=k+1
            floor=low
            break
    if not grid.o[due]:return due,'exit_missing',None,None,floor
    price=min(floor,grid.o[due]) if floor is not None else grid.o[due]
    return due,'stop' if floor is not None else 'time',price,quote(p,bp,x,price),floor
