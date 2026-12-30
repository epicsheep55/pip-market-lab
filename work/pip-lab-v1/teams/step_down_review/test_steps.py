"""No historical inputs. Synthetic exact-edge and path-dependence witnesses."""
import runpy
from pathlib import Path
from types import SimpleNamespace as NS
from fractions import Fraction as F
from itertools import product
from copy import deepcopy
HERE=Path(__file__).resolve().parent
l=NS(**runpy.run_path(str(HERE/'ledger.py')))
m=l.m
A,B,C=m.SYMBOLS
H=m.HOUR
def generated(n=160):
    return {s:NS(o=[100]*n,h=[110]*n,l=[100]*n,c=[105]*n)for s in m.SYMBOLS}
def absent(g,i):
    for a in (g.o,g.h,g.l,g.c):a[i]=0

def pair(data,events,*,end=160,case='standard',opening=m.STARTING_CASH):
    clock=[(i,{'recovery':events.get(i)})for i in range(30,end,6)]
    f,a=[l.simulate(data,clock,end,case,'recovery',policy,origin=0,opening=opening) for policy in l.POLICIES]
    return f[0],a[0],l.compare_pair(f[0],a[0],f[1],a[1])
def arithmetic():
    n=0
    for case,p,x,y in product(m.TERMS,(m.SMALL,m.REGULAR),(1,3,100,100000001),(1,23,83,85,100,2890001)):
        bp,fee,_=m.TERMS[case]
        ratio={'standard':F(199,200),'existing':F(199,200),'stress':F(197,200),'free':F(1)}[case]
        dollars=F(p,m.UNIT)*F(y,x)*ratio**2
        assert m.quote(p,bp,x,y)==int(dollars*10**6)*100000
        n+=1
    assert m.FEE==306450000 and m.DEPOSIT==4624177275
    for name,terms in m.TERMS.items():
        bp,fee,dep=terms
        for setup in (0,dep):
            hi=10*(m.REGULAR+fee+setup)
            lo=10*(m.SMALL+fee+setup)
            assert m.choice(hi,setup,terms,True)==(m.REGULAR,(),None)
            assert m.choice(hi-1,setup,terms,True)==(m.SMALL,('ten_percent',),())
            assert m.choice(lo,setup,terms,True)==(m.SMALL,('ten_percent',),())
            assert m.choice(lo-1,setup,terms,True)==(None,('ten_percent',),('ten_percent',))
            assert m.choice(lo,setup,terms,False)==(None,('ten_percent',),None)
            assert m.choice(m.REGULAR-1,setup,terms,True)==(None,('cash','ten_percent'),None)
    assert m.choice(6*m.UNIT,0,(400,m.FEE,0),True)[2] is None
    assert m.choice(6*m.UNIT,20*m.UNIT//100,m.TERMS['standard'],True)[2] is None
    # 62 passes the other tests, 42 has to retest the stricter fixed charge.
    assert m.choice(5*m.UNIT,0,(0,12*m.UNIT//1000,0),True)[2]==('round_trip',)
    return dict(exact_gross=n,edge_checks=51)
def reversal():
    # Full $8 start. Three synthetic adverse exits make a fresh destination's
    # 62-cent debit unaffordable while leaving a repeat destination affordable.
    results=[]
    for last,subsequent,quoted in [(72,B,100),(1,A,150)]:
        data=generated()
        for i,x in [(31,1),(37,1),(43,last)]:data[A].l[i]=x
        data[subsequent].o[97]=quoted
        data[subsequent].h[97]=max(quoted,110)
        events={30:A,36:A,42:A,48:subsequent,102:subsequent}
        fixed,alt,diff=pair(data,events)
        first=alt['trades'][3]
        assert first['ticket']==42 and alt['first_42']==48*H
        assert alt['first_return']==alt['first_same']==102*H and alt['later_62']==1
        assert alt['trades'][4]['ticket']==62 and alt['trades'][4]['deposit']==0
        assert diff['shared_trades']==3 and diff['from_first_small_sales']==2
        assert fixed['bought']==3 and alt['sold']==5
        if last==72:
            assert first['net']<0 and first['deposit']==m.DEPOSIT
            assert not diff['restored'] and alt['crossings']==0 and alt['after_cross'] is None
        else:
            assert first['net']>0 and first['deposit']==0
            assert diff['restored'] and alt['crossings']==1
            assert alt['first_cross']==97*H and alt['after_cross']==102*H
            _,unreal,without=pair(data,{30:A,36:A,42:A,48:A})
            assert unreal['crossings']==1 and not without['restored']
        results.append(dict(synthetic=True,first_small_net=first['net'],crossings=alt['crossings'],
                            following_large=alt['later_62'],restored=diff['restored']))
    return results
def sparse():
    high=65*m.UNIT//10
    d=generated()
    f,a,c=pair(d,{30:A},opening=45*m.UNIT//10)
    assert a['first_attempt']==30*H and a['first_42'] is None and a['sizes']['42']['blocked']==1
    assert a['cash']==f['cash'] and c['delta_terminal']==0
    f,a,_=pair(d,{30:A},opening=m.UNIT//2)
    assert a['sizes']['42']['tested']==0
    absent(d[A],31)
    _,a,_=pair(d,{30:A,36:A},opening=high)
    assert a['first_attempt']==30*H and a['first_42']==36*H and a['trades'][0]['deposit']==m.DEPOSIT
    assert a['sizes']['42']['missing_fill']==1
    _,a,_=pair(d,{30:A},opening=m.STARTING_CASH)
    assert a['first_attempt'] is None and a['sizes']['62']['missing_fill']==1
    assert a['cash']==m.STARTING_CASH
    for gap,stop in [(36,False),(36,True),(79,False)]:
        d=generated()
        absent(d[A],gap)
        if stop:d[A].l[gap-1]=70
        _,a,c=pair(d,{30:A,36:B,42:A},opening=high)
        t=a['trades'][0]
        assert t['reason']==('exit_missing' if gap==79 or stop else 'held_missing')
        assert a['fees']==m.FEE and a['sales']==a['sold']==a['stops']==0
        assert a['closing'] is None and c['delta_terminal'] is None
        if gap==36:assert a['decisions']['occupied']==1
        assert a['decisions']['frozen']==sum(i>gap for i in range(30,160,6))
    return dict(sole_failure=True,missing_entry_retries=1,unresolved_cases=3)
def prices():
    d=generated()
    d[A].l[31]=95
    f,_,_=pair(d,{30:A})
    _,a,_=pair(d,{30:A},opening=65*m.UNIT//10)
    assert f['stops']==0 and a['stops']==1
    for trigger,following in [(31,90),(35,65),(78,90)]:
        d=generated()
        d[A].l[trigger]=85
        d[A].l[trigger+1]=d[A].o[trigger+1]=following
        f,a,_=pair(d,{30:A,36:B},opening=5*m.UNIT,case='free')
        assert a['stops']==1 and a['trades'][0]['exit_price']==min(following,85)
        if trigger==35:assert a['bought']==1
        if trigger==78:assert a['trades'][0]['duration']==48
    d=generated()
    d[A].l[29]=99
    d[B].l[29]=99
    assert next(m.schedules(d,30,90))[1]['recovery']==A
    for i in range(5,30):
        g=deepcopy(d)
        absent(g[A],i)
        assert next(m.schedules(g,30,90))[1]['recovery']==B
    absent(d[A],30)
    assert next(m.schedules(d,30,90))[1]['recovery']==A
    g=generated()
    g[A].l[29]=99
    g[A].c[29]=110
    assert m.classify(g[A],30)=='recovery'
    g[A].c[29]=111
    assert m.classify(g[A],30)=='continuation'
    g[A].c[29]=100
    assert m.classify(g[A],30)is None
    assert not pair(g,{30:A},end=79)[0]['bought'] and pair(g,{30:A},end=80)[0]['bought']==1
    return dict(size_changes_stop=True,threshold_and_exit_examples=3,all_lookback_gaps=25,late_cutoff=True)
def exercise():
    return dict(arithmetic=arithmetic(),reversal=reversal(),sparse=sparse(),prices=prices())
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions disabled')
    print(exercise())
