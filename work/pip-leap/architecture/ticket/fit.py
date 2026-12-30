"""Offline ceilings only. No trading libraries. All monetary values use integer micro-USDC or exact fractions."""
from fractions import Fraction as Q
from boundary import MARKS,fee,need
from storage_proof import verify
PIN='c7de0f3ee2e97a69b1a4d20539452a01940a988434f645894a21806748f4dab1'
TARGETS=(420000,620000,820000)
FALLBACK=(754475,767350)
MIN,LIMIT=TARGETS[0],TARGETS[-1]
CAP=50000
RESERVE=5000000
GAS=1000000
SOL=10000000
UNIT=100000
def ceil(x):
    return -(-x//1)
def as_100k(x):
    y=x*UNIT
    need(y.denominator==1,'fraction')
    return int(y)
def cost(lamports,mark):
    return lamports*Q(mark)/1000
def admissions(target,mark,holds):
    need(type(mark)is str and mark in MARKS and type(target)is int and target in TARGETS,'invalid size')
    need(type(holds)is int and 0<holds<=RESERVE,'reserve')
    limit=LIMIT-cost(CAP+RESERVE,mark)
    if limit<MIN:return None,None,False
    initial=min(target,limit//1)
    revise=initial<target
    result=initial if not revise else min(target,(LIMIT-cost(CAP+holds,mark))//1)
    need(MIN<=initial<=result<=target,'sizing')
    return initial,result,revise
def margin(p,deposit,fee_in,mark):
    return Q(97*p,100)-cost(CAP,mark)-Q(85,100)*(p+cost(deposit+fee_in,mark))
def threshold(deposit,fee_in,mark):
    # Strict inequality. A principal counted in whole micro-USDC must exceed the boundary.
    bound=(cost(CAP,mark)+Q(85,100)*cost(deposit+fee_in,mark))*Q(100,12)
    return bound//1+1
def case(mark,target,token,rents):
    need(token in (165,170) and type(token)is int,'program')
    need(type(rents)in(tuple,list)and len(rents)==2 and all(type(x)is int for x in rents)
         and 100000<=rents[0]<=rents[1]<=2500000,'deposits')
    candidate=rents[int(token==170)]
    both=rents[0]+candidate
    initial,p,trim=admissions(target,mark,both)
    item=dict(mark=mark,token=token,plan=target,initial=initial,principal=p,measured_step=trim,
              screen_per_side=fee(mark),reserved_lamports=both if trim else RESERVE,
              blocked=p is None,models=[])
    if p is None:return item
    item['min_back_at_cap']=ceil(Q(95*p,100)+cost(2*CAP,mark))
    item['min_back_at_screen']=ceil(Q(95*p,100)+2*fee(mark))
    for name,dep in [('existing',0),('token',candidate),('both',both)]:
        gas=SOL-dep-CAP
        total=p+cost(CAP+dep,mark)
        nofee=margin(p,dep,0,mark)
        allowance=margin(p,dep,CAP,mark)
        low=threshold(dep,0,mark)
        high=threshold(dep,CAP,mark)
        need((low<=p)==(nofee>0)and(high<=p)==(allowance>0),'threshold disagreement')
        cash=gas>=GAS+3*CAP and total<=LIMIT and p<=7667100
        disposition=('debit'if not cash else 'blocked'if nofee<=0 else
                     'fee-sensitive'if allowance<=0 else 'needs price')
        # ''zero'' is a bound. A real entry always carries a positive charge.
        item['models'].append(dict(creates=name,storage=dep,gas_left=gas,
           min_p_at_zero=low,min_p_at_cap=high,stop_at_zero=nofee>0,stop_at_cap=allowance>0,
           opening_sub=as_100k(total),storage_sub=as_100k(cost(dep,mark)),
           headroom_sub=as_100k(LIMIT-total),cash=cash,status=disposition))
    return item

def compute(observations):
    state=[r['status']for r in observations]
    rents=[o['value']if o['status']=='ok'else f for o,f in zip(observations,FALLBACK,strict=True)]
    # Do not combine an observed first figure with an inconsistent assumed second.
    if rents[0]>rents[1]:rents=list(FALLBACK);state=['assumed pair','assumed pair']
    result=[case(m,t,b,rents)for m in MARKS for t in TARGETS for b in (165,170)]
    return dict(rents=rents,source=state,observations=observations,marks=list(MARKS),
       fee_cap=CAP,minimum=MIN,limit=LIMIT,sol_lamports=SOL,precision=UNIT,
       first_block_rate_fraction=[(LIMIT-MIN)*1000,CAP+RESERVE],grid=result)
def grid():
    return compute(verify(PIN))

if __name__=='__main__':
    z=grid()
    print(z['rents'],z['source'])
    for item in z['grid']:
        if item['mark']=='61.29':print(item['token'],item['plan'],item['principal'],
            [m['status']for m in item['models']])
