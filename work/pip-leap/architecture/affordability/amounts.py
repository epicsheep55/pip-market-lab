"""Exact entry costs in micro-USDC. Inputs are released public pool records."""
from fractions import Fraction as F
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
D=ROOT.parent/'depth'
sys.path.insert(0,str(D))
import interior
from reconcile import verify_frame
from collections import Counter

ORIGINAL=723662
CEILING=820000
MINIMUM=420000
ONE_SIDE=50000
SETUPS={'existing':0,'target':767350,'two':1521825}
ANCHOR=F(6129,100)
TOKENS=('JUP','RAY','PYTH')

def require(test,note):
    if not test:raise ValueError(note)

def charge(lamports,mark):
    require(type(lamports)is int and 0<=lamports<2**64,'native charge')
    require(isinstance(mark,F) and mark>0,'SOL mark')
    return mark*lamports/1000

def threshold(deposit):
    require(type(deposit)is int and deposit in SETUPS.values(),'deposit')
    return F((CEILING-ORIGINAL)*1000,deposit+ONE_SIDE)

def terms(mark,deposit):
    trigger=threshold(deposit)
    reserve=charge(deposit,mark)
    first=charge(ONE_SIDE,mark)
    remaining=CEILING-reserve-first
    fits=(ORIGINAL<=remaining)
    require(fits==(mark<=trigger),'mark or principal threshold')
    maximum=remaining.numerator//remaining.denominator
    actual=min(ORIGINAL,maximum) if maximum>=MINIMUM else None
    require(maximum<=remaining<maximum+1,'principal truncation')
    require(actual is None or MINIMUM<=actual<=ORIGINAL and actual+first+reserve<=CEILING,'cap')
    return dict(mark=mark,threshold=trigger,reserve=reserve,open_fee=first,unadjusted=ORIGINAL+first+reserve,
        headroom=remaining-ORIGINAL,within=fits,maximum=maximum,adjusted=actual)

def reference(view):
    p=view['pools']['WSOL-USDC']
    if view['bank']is None or view['clock']is None:
        return None,'missing bank'
    if p['ok']is not True:return None,p['why']
    try:interior.shape(p)
    except interior.Refuse as err:return None,str(err)
    require({p['t0'],p['t1']}=={'WSOL','USDC'},'wrong spot market')
    native_per_atom=F(p['sqrt'],interior.Q)**2
    return 1000*(native_per_atom if p['t0']=='WSOL' else 1/native_per_atom),None

def sale_terms(row,received,exit_mark):
    require(type(received)is int and 0<received<2**64,'sale')
    require(type(row['adjusted'])is int and MINIMUM<=row['adjusted']<=ORIGINAL,'principal')
    closing=charge(ONE_SIDE,exit_mark)
    gross=received-row['adjusted']
    in_fees=gross-row['open_fee']-closing
    net=in_fees-row['reserve']
    cost=row['adjusted']+row['open_fee']+closing+row['reserve']
    require(received==cost+net,'balance mismatch')
    return dict(exit_fee=closing,sale=received,before_charges=gross,
        after_fees=in_fees,after_deposit=net,break_even=-(-cost.numerator//cost.denominator),
        result='favorable' if net>0 else 'even' if net==0 else 'unfavorable')

def quote(a,b,token,style,principal):
    require(type(principal)is int and MINIMUM<=principal<=ORIGINAL,'invalid size')
    opened=interior.path(a,token,style,False,principal)
    if not opened['available']:return dict(stage='purchase',why=opened['reason'],pool=opened['pool'])
    quantity=opened['atoms']
    answer=dict(quantity=quantity)
    if a['clock']is None or b['clock']is None or b['bank']<=a['bank'] or not 900<=b['clock']-a['clock']<=1140:
        return answer|dict(stage='time',why='unmatched time or slot')
    closed=interior.path(b,token,style,True,quantity)
    if not closed['available']:
        return answer|dict(stage='sale',why=closed['reason'],pool=closed['pool'])
    require(closed['legs'][0]['gross']==quantity and closed['legs'][-1]['dst']=='USDC','different amount')
    return answer|dict(sale=closed['atoms'],stage='priced')

def check_old(old,record):
    require(old.get('quantity')==record['buy'].get('atoms'),'baseline acquired lot')
    require(old.get('sale')==record['delayed'].get('atoms'),'baseline sale')
    require((old['stage']=='priced')==record['delayed']['available'],'price mismatch')

def pair(a,b,cert):
    verify_frame(a)
    verify_frame(b)
    slot=cert['index']
    require(type(slot)is int and 2<=slot<=9,'slot')
    require([x['slot']for x in (a,b)]==[str(slot)+s for s in 'ab'],'calendar')
    start,x=reference(a)
    end,y=reference(b)
    setup={k:terms(start,v) if start else None for k,v in SETUPS.items()}
    stamp=dict(index=slot,begin=start,end=end,open_reason=x,exit_reason=y,
        first_slot=a['bank'],second_slot=b['bank'],first_time=a['clock'],second_time=b['clock'],accounts=setup)
    result=[]
    for coin in TOKENS:
        for style in ('direct','bridge'):
            base=quote(a,b,coin,style,ORIGINAL)
            recorded,=[q for q in cert['readings'] if q['asset']==coin and q['style']==style]
            check_old(base,recorded)
            common=dict(index=slot,asset=coin,style=style,original=base)
            for name,t in setup.items():
                row=common|dict(case=name)
                if t is None:
                    row.update(state='no opening mark',detail=x)
                elif t['adjusted']is None:
                    row.update(state='below minimum')
                else:
                    actual=t['adjusted']
                    leg=quote(a,b,coin,style,actual)
                    require(actual!=ORIGINAL or base==leg,'quote mismatch')
                    row.update(size=actual,resized=actual<ORIGINAL,leg=leg)
                    if leg['stage']!='priced':
                        row.update(state=leg['stage'],detail=leg['why'])
                    elif end is None:row.update(state='no closing mark',detail=y)
                    else:row.update(state='complete',outcome=sale_terms(t,leg['sale'],end))
                result.append(row)
    require(len(result)==18,'row count')
    return stamp,result

