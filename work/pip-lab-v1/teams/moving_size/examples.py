"""Adversarial examples using invented returns only."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from ledger import START, FLAT, UNIT, ticket, replay, amounts, account, experiment, RATES, peak_drop
from sources import BOUNDS, ENDPOINTS, H, verify_event, check, when

ORIGIN=BOUNDS[0]
HOLD={key:dict(ratio_hex=(1.).hex()) for key in ENDPOINTS}


def fake(values,clocks=None):
    if clocks is None:
        clocks=[i*30 for i in range(len(values))]
    orders=[]
    for offset,r in zip(clocks,values,strict=True):
        d=ORIGIN+H*offset
        orders.append([d,'A',d+H,d+25*H,'time',float(r).hex()])
    return orders


def rejected(action):
    try:
        action()
    except (ValueError,KeyError):
        return True
    return False


def examples():
    checked=[]
    def assert_case(tag,x):
        check(x and tag not in checked,tag)
        checked.append(tag)
    for rate,(_,f) in RATES.items():
        assert_case('initial '+rate,ticket(START,'flat',f)==ticket(START,'moving',f)==FLAT)
        assert_case('cent truncation '+rate,ticket(START-1,'moving',f)==FLAT-10_000
                    and ticket(START+1,'moving',f)==FLAT)
        bound=10*(FLAT+2*f)
        assert_case('flat fee minimum '+rate,ticket(bound,'flat',f)==FLAT and ticket(bound-1,'flat',f) is None)
    assert_case('moving no static ceiling',ticket(80_000*UNIT,'moving',6200)==6200*UNIT)
    assert_case('zero size',ticket(1,'moving',0) is None)
    assert_case('rounding discontinuity',ticket(258064,'moving',6200)==10_000 and ticket(258065,'moving',6200) is None)
    assert_case('raw ratio',amounts(620000,600/499,2000,3100)[1]==742512-3100
                and amounts(620000,round(600/499,12),2000,3100)[1]==742511-3100)
    assert_case('fixed fees charged twice',amounts(FLAT,1.,0,6200)==(FLAT+6200,FLAT-6200,0,-12400))
    def bar(s,h):
        return (100.,100.) if h!=ORIGIN+H else (100.,85.)
    def gap(s,h):
        return (72.,71.) if h==ORIGIN+6*H else (100.,95.)
    def absent(s,h):
        if h==ORIGIN+5*H:
            raise KeyError('no bar')
        return 100.,99.
    def expiry(s,h):
        return (110.,10.) if h==ORIGIN+25*H else (100.,97.)
    def verify(quote,row,prior=ORIGIN-H):
        verify_event(quote,row,ORIGIN,BOUNDS[1],prior)
        return True
    e=fake([1.1])[0]
    assert_case('entry hour stop',verify(bar,e[:3]+[ORIGIN+H,'stop',(.85).hex()]))
    assert_case('open below trigger',verify(gap,e[:3]+[ORIGIN+6*H,'stop',(.72).hex()]))
    assert_case('ignore expiry low',verify(expiry,e))
    assert_case('mismatched sale',rejected(lambda:verify(gap,e)))
    assert_case('missing hold',rejected(lambda:verify(absent,e)))
    assert_case('order at prior sale',rejected(lambda:verify(expiry,e,ORIGIN)))
    assert_case('forced endpoint',rejected(lambda:verify_event(expiry,e,ORIGIN,e[3],ORIGIN-H)))
    events=fake([1.5,1.2,.95],[0,4416,8760])
    schedules,comparisons=experiment(events,HOLD)
    standard=comparisons['moving_minus_flat']['standard']
    assert_case('two attractive endpoints hide shrinking gain',
                (standard['year'],standard['full'],standard['extension'],standard['improvement'])==
                (23166905,14163035,-9003870,False))
    selected=schedules['moving|standard']['trades']
    assert_case('carry at both boundaries',selected[1][6]==selected[0][12] and selected[2][6]==selected[1][12])
    assert_case('no rounding of net',selected[0][7]<selected[1][7]<selected[2][7] and
                selected[2][7]==selected[1][12]*775//100_000_000*10_000)
    path,detail=account(fake([1.5,1.15988067,.85]),'moving','standard',HOLD)
    annual=path['year']
    assert_case('no-best sign flip',annual['net']-annual['best']==24 and annual['no_best_net']==-81)
    assert_case('resized after removal',detail['year']['no_best_resized']==2)
    path,detail=account(fake([1.5]+[.85]*19+[1.1]),'flat','standard',HOLD)
    annual=path['year']
    assert_case('omission breaks funding',annual['first_block'] is None and annual['no_best_net'] is None
                and annual['no_best_n']==19 and annual['no_best_block']==ORIGIN+600*H)
    path,_=account(fake([.85]*19+[5.]),'flat','standard',HOLD)
    assert_case('blocked winner not counted',len(path['trades'])==19 and path['year']['net'] is None
                and path['year']['first_block']==ORIGIN+570*H and path['monthly']==[])
    path,_=account(fake([1.02,1.02,1.6],[0,30,8760]),'flat','standard',HOLD)
    assert_case('winner tie and no horizon leakage',path['year']['best_decision']==ORIGIN and
                path['full']['best_decision']==BOUNDS[2])
    path,_=account(fake([.8,.9]),'moving','higher',HOLD)
    assert_case('all losing no omission',path['year']['net']==path['year']['no_best_net'] and
                path['year']['best_decision'] is None and path['year']['best']==0)
    assert_case('loss shrinks principal',path['trades'][1][7]<FLAT)
    path,_=account(fake([1.2],[738]),'moving','standard',HOLD)
    m,n=path['monthly'][:2]
    assert_case('entry month paid, sale month credited',m['open_cost']==FLAT+3100 and m['net']==0 and
                m['cash_end']==START-FLAT-3100 and n['buys']==0 and n['n']==1 and n['net']>0 and n['open_cost']==0)
    assert_case('passive no extra charges',path['year']['sol']==path['full']['sol']==amounts(FLAT,1.,2000,3100)[3])
    assert_case('all monthly ledgers balance',all(m['open_cost']+m['cash_end']==m['end'] for m in path['monthly']))
    path,_=account(fake([1.8,.9,1.02,.92]),'moving','higher',HOLD)
    values=[START]+[r[12] for r in path['trades']]
    assert_case('draw from peak not start',path['year']['draw']==max(max(values[:i+1])-s for i,s in enumerate(values)))
    path,_=account([], 'moving','higher',HOLD)
    assert_case('zero sales',len(path['monthly'])==16 and path['year']['net']==0 and path['full']['maximum'] is None)
    # Deliberately choose the interior of an exact single-dollar outcome in binary64.
    for target in [4_000,10_000,48_000]:
        q,f=RATES['standard']
        ratio=(FLAT+target*UNIT+2*f+.5)/(FLAT*((1_000_000-q)/1_000_000)**2)
        path,detail=account(fake([ratio]),'moving','standard',HOLD)
        assert_case('inclusive target '+str(target),path['year']['net']==target*UNIT and path['year']['four']==1
                    and path['year']['ten']==int(target>=10000) and detail['year']['net_48k']==(target>=48000))
    return dict(checks=len(checked),passed=checked,synthetic=True)


if __name__=='__main__':
    print(examples())
