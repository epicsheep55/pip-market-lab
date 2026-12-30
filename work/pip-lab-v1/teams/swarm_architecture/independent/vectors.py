"""Invented PIP-234 challenges. No imports of the implementation or market data."""
from dataclasses import dataclass, replace
from random import Random

T=1_700_000_000
P=620_000
VOL=1_000_000_000_000
FRESH=('L','ABC',T,999,1001,P,P,VOL)
ONE={('L','ABC'):('sol:alpha','small','USD',P,True)}
OPEN={'L':(8,0,False),'R':(4,0,False)}
@dataclass(frozen=True)
class Case:
    tag: str
    rows: tuple
    catalog: dict
    providers: dict
    now: int=T
    ticket: int=P
    capacity: int=12
    last: dict|None=None
    turn: int=0
    expect: tuple|None=None

def patch(row,i,value):
    return row[:i]+(value,)+row[i+1:]
def single(tag,ok=True,rows=(FRESH,),catalog=ONE,providers=OPEN,**kwargs):
    return Case(tag,rows,catalog,providers,expect=(('L','ABC'),) if ok else (), **kwargs)
def boundary():
    yield single('exact')
    yield single('empty',False,rows=())
    yield single('unknown instrument',False,catalog={})
    yield single('unknown provider',False,providers={})
    yield single('unavailable L',False,providers={'R':OPEN['R']})
    yield single('treasury cap exactly ticket',True,ticket=P)
    yield single('below minimum',False,ticket=P-1)
    yield single('depth too small',False,ticket=P+1)
    yield single('one research slot',True,capacity=1)
    for age in (0,1,59,60,61,3600,-1,-60):
        yield single(f'age {age}',0<=age<=60,rows=(patch(FRESH,2,T-age),))
    for last in (0,1,299,300,301,86400,-1):
        yield single(f'cooldown {last}',last>=300,last={'sol:alpha':T-last})
    yield single('unrelated cooldown',last={'sol:beta':T})
    for slots,until,denied in ((8,0,True),(1,T+1,False),(1,T,False),(1,T-1,False),(0,0,False),(0,T,True)):
        yield single(f'budget {(slots,until,denied)}',slots>0 and until<=T and not denied,
                     providers={'L':(slots,until,denied)})
    for i,values in [(0,('',' ',None,'L?')), (1,('','abc','ABC\n',None,'ABC ','AB C')),
                     (2,(True,T+.0,'1700000000',None,-1)),
                     (3,(0,-1,True,999.0,None,1002,998)),
                     (4,(0,-1,True,1001.0,None,998,1002)),
                     (5,(0,-1,False,P-1,float(P),None)),(6,(0,-1,True,P-1,float(P),None)),
                     (7,(0,True,VOL-1,float(VOL),None))]:
        for value in values:
            yield single('row %d %r'%(i,value),False,rows=(patch(FRESH,i,value),))
    for i,values in [(0,('','?','X'*97,'sol:asset\n',None)),(1,('','?','X'*97,'group ',None)),
                     (2,('','usd','USDX',None)),(3,(0,-1,True,P+1,float(P),None)),(4,(False,0,None))]:
        for value in values:
            yield single('catalog %d %r'%(i,value),False,catalog={('L','ABC'):patch(ONE['L','ABC'],i,value)})
    for denom in ('USD','USDT','USDC'):
        yield single('currency '+denom,catalog={('L','ABC'):patch(ONE['L','ABC'],2,denom)})
    for field in (0,1):
        yield single('identifier length '+str(field),catalog={('L','ABC'):patch(ONE['L','ABC'],field,'A'*96)})
    for i in (3,4,5,6,7):
        valid=patch(FRESH,2,T-1)
        broken=patch(FRESH,i,0)
        yield single('invalid newest '+str(i),False,rows=(valid,broken))
        yield single('invalid old '+str(i),True,rows=(FRESH,patch(broken,2,T-1)))
        yield single('invalid tie '+str(i),False,rows=(FRESH,broken))
    a=patch(FRESH,5,P+1)
    for tag,ok,rows in (
        ('equal conflict',False,(FRESH,a)),
        ('repeat conflict',False,(FRESH,a,FRESH,FRESH)),
        ('old conflict',True,(patch(a,2,T-1),patch(FRESH,2,T-1),FRESH)),
        ('fresher too wide',False,(patch(FRESH,2,T-1),patch(a,4,1002))),
        ('future cannot refresh',False,(patch(FRESH,2,T-61),patch(a,2,T+1))),
        ('stale cannot block',True,(FRESH,patch(a,2,T-61))),
        ('future cannot block',True,(FRESH,patch(a,2,T+1))),
        ('exact duplication',True,(FRESH,)*4096)):
        yield single(tag,ok,rows)
def aliases():
    other=patch(FRESH,0,'R')
    catalog={**ONE,('R','ABC'):('eth:alpha','small','USD',P,True)}
    yield Case('same display label',(FRESH,other),catalog,OPEN,expect=(('L','ABC'),('R','ABC')))
    yield Case('same label one cooldown',(FRESH,other),catalog,OPEN,last={'sol:alpha':T},expect=(('R','ABC'),))
    same={**ONE,('R','ABC'):ONE['L','ABC']}
    yield Case('same canonical two venues',(FRESH,other),same,OPEN,expect=(('L','ABC'),))
    yield Case('other venue valid on block',(FRESH,other),same,{**OPEN,'L':(8,T+1,False)},expect=(('R','ABC'),))
    yield Case('other venue valid on denial',(FRESH,other),same,{**OPEN,'L':(8,0,True)},expect=(('R','ABC'),))
    yield Case('global cooldown',(FRESH,other),same,OPEN,last={'sol:alpha':T},expect=())
    yield Case('volume improves quote',(FRESH,patch(other,7,VOL+1)),same,OPEN,expect=(('R','ABC'),))
    yield Case('worse spread bigger volume',(patch(FRESH,7,2*VOL),patch(other,3,1000)),same,OPEN,expect=(('R','ABC'),))
    yield Case('worse depth bigger volume',(patch(FRESH,7,2*VOL),patch(patch(other,5,P+1),6,P+1)),same,OPEN,expect=(('R','ABC'),))
    yield Case('one sided depth',(FRESH,patch(other,5,20*P)),same,OPEN,expect=(('L','ABC'),))
    alias=patch(FRESH,1,'XYZ')
    yield Case('different label same canonical',(FRESH,alias),{**ONE,('L','XYZ'):ONE['L','ABC']},OPEN,expect=(('L','ABC'),))
    yield Case('two routes one slot',(patch(alias,3,1000),FRESH,other),
               {**same,('L','XYZ'):('sol:beta','small','USDC',P,True)},
               {**OPEN,'L':(1,0,False)},expect=(('L','XYZ'),))
def groups():
    q=tuple(('L',f'A{i:02d}',T,1000,1001,P,P,VOL+i)for i in range(20))
    catalog={('L',row[1]):('sol:'+row[1],'big','USDT',P,True)for row in q}
    q+=(('R','B',T,999,1001,P,P,VOL),('R','C',T,999,1001,P,P,VOL))
    catalog['R','B']=('btc:b','mid','USD',1,True)
    catalog['R','C']=('eth:c','tiny','USD',P,True)
    for turn in range(6):
        for cap in (1,2,3,4,12):
            yields=[('L','A19'),('R','B'),('R','C')]
            ix=turn%3
            derives=yields[ix:]+yields[:ix]+[('L',f'A{i:02d}') for i in range(18,11,-1)]
            yield Case('group %d %d'%(turn,cap),q,catalog,OPEN,turn=turn,capacity=cap,expect=tuple(derives[:cap]))
def generated(n,seed):
    r=Random(seed)
    catalog={}
    quotes=[]
    names=('v0','v1','v2','v3','v4','v5')
    providers={'v0':(3,T,False),'v1':(5,0,False),'v2':(13,0,False),'v3':(21,0,True),
               'v4':(45,T+1,False),'v5':(0,0,False)}
    last={}
    for i in range(n):
        venue=r.choice(names)
        index=i if i<10 else r.randrange(max(10,int(n*.68)))
        asset='chain:%d'%index
        pair='pair:%d'%i
        label='g'+str(index%7)
        catalog[venue,pair]=(asset,label,r.choice(('USD','USDT','USDC','X')),r.choice((1,P,P,P+1)),r.randrange(10)!=0)
        if r.randrange(14)==0:last[asset]=T-r.randrange(-1,500)
        at=T-r.randrange(-2,73)
        bid=r.randrange(500,100000)
        ask=bid+r.randrange(1,130)
        q=(venue,pair,at,bid,ask,r.randrange(P-100000,P*3),r.randrange(P-100000,P*3),r.randrange(VOL//2,VOL*7))
        quotes.append(q)
        dice=r.randrange(15)
        if dice==0:quotes.append(q)
        elif dice==1:quotes.append(patch(q,5,P+10))
        elif dice==2:quotes.append(patch(q,2,at-1))
        elif dice==3:quotes.append(patch(patch(q,2,at+1),3,0))
    return Case('generated %d %d'%(n,seed),tuple(quotes),catalog,providers,turn=seed%9,
                capacity=seed%19+1,last=last)
def all_cases():
    yield from boundary()
    yield from aliases()
    yield from groups()
    for seed in range(40,56):yield generated(192,seed)
    yield generated(1000,73)
    yield generated(20000,85)
