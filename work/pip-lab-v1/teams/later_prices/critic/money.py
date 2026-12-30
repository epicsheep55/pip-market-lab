"""Independent fixed-ticket accounting for invented schedules. All money is microdollars."""
from collections import defaultdict
from math import floor

from clocks import H,NAMES,artificial,stamp

CASES={'small':(8_000_000,620_000,820_000),
       'scaled':(40_000_000_000,3_100_000_000,4_100_000_000)}
RATES={'lower':(1000,310),'standard':(2000,3100),'higher':(5000,6200)}
MONTHS=(8,9,10,11)


def feasible(equity,p,cap,f):
    return p+2*f<=cap and 10*(p+2*f)<=equity


def credit(p,ratio,q,f):
    factor=(1_000_000-q)/1_000_000
    return floor(p*factor**2*ratio)-f


def target(change,opening):
    gap=100*change-opening
    return int(gap>0)-int(gap<0)


def summarize(rows,case,rate):
    start,p,cap=CASES[case]
    q,f=RATES[rate]
    debit=p+f
    gross=proportional=fixed=0
    changes=[]
    by_asset=defaultdict(int)
    months={m:dict(spent=0,recovered=0,closed=0,n=0) for m in MONTHS}
    peak=start
    draw=0
    last_sale=-1
    blocked=None
    funded=0
    equity=start
    for decision,sale,ratio,asset,why in rows:
        assert decision>last_sale and decision%6==0 and decision+25<H
        assert asset in NAMES and ratio>0 and why in ('stop','time')
        assert (sale==decision+25 if why=='time' else decision<sale<decision+25 and ratio<=.85)
        if blocked is None:
            if feasible(equity,p,cap,f):
                funded+=1
            else:
                blocked=decision
        proceeds=credit(p,ratio,q,f)
        change=proceeds-debit
        changes.append(change)
        gross+=credit(p,ratio,0,0)-p
        proportional+=credit(p,ratio,q,0)-p
        fixed+=credit(p,ratio,0,f)-debit
        equity+=change
        peak=max(peak,equity)
        draw=max(draw,peak-equity)
        months[stamp(decision+1).month]['spent']+=debit
        close=months[stamp(sale).month]
        close['recovered']+=proceeds
        close['closed']+=change
        close['n']+=1
        by_asset[asset]+=change
        last_sale=sale
    net=equity-start
    assert net==sum(changes)==proportional-2*f*len(rows)==sum(by_asset.values())
    assert fixed==gross-2*f*len(rows)
    settled=cash=start
    for m,rec in months.items():
        opening=settled
        settled+=rec['closed']
        cash+=rec['recovered']-rec['spent']
        held=settled-cash
        expected=debit*sum(stamp(d+1).month<=m<stamp(s).month for d,s,*_ in rows)
        assert held==expected and held in (0,debit)
        rec.update(opening=opening,settled=settled,cash=cash,held=held,
                   vs_opening=target(rec['closed'],opening),vs_initial=target(rec['closed'],start))
    assert cash==settled==equity
    best_sale=max(enumerate(changes),key=lambda pair:pair[1],default=(None,0))
    best_month=max(months,key=lambda m:months[m]['closed'])
    funded_change=sum(changes[:funded])
    return dict(n=len(rows),net=net,blocked=blocked,funded=funded,funded_change=funded_change,
                budget_end=None if blocked is not None else equity,
                gross=gross,proportional=proportional,fixed=fixed,draw=draw,
                best_row=best_sale[0] if best_sale[1]>0 else None,
                best_month=best_month if months[best_month]['closed']>0 else None,
                by_asset=dict(by_asset),months=months,changes=changes)


def omitted(rows,case,rate):
    base=summarize(rows,case,rate)
    no_sale=summarize([r for i,r in enumerate(rows) if i!=base['best_row']],case,rate)
    no_month=summarize([r for r in rows if stamp(r[1]).month!=base['best_month']],case,rate)
    assert no_sale['net']==base['net']-max([0]+base['changes'])
    assert no_month['net']==base['net']-max([0]+[m['closed'] for m in base['months'].values()])
    return base,no_sale,no_month


def count_witness():
    _,orders,hold=artificial(3)
    output={}
    for case,(start,p,cap) in CASES.items():
        for name,(q,f) in RATES.items():
            b,s,m=omitted(orders,case,name)
            passive=credit(p,hold,q,f)-(p+f)
            assert b['n']==b['funded']==100 and b['blocked'] is None
            assert 0<b['net']<passive and b['budget_end']==start+b['net']
            assert s['n']==99 and s['budget_end']>start
            assert m['n']<99 and m['budget_end']>start
            assert b['by_asset']=={NAMES[0]:b['net']}
            assert b['changes'][:3]==[credit(p,.85,q,f)-p-f]*3
            assert all(change>0 for change in b['changes'][3:])
            output[case+'|'+name]=dict(funded=b['funded'],residual=s['n'],without_month=m['n'],
                                        strongest_name_share_of_net=1,beats_cash=True,beats_passive=False,
                                        positive_without_best=True,positive_without_month=True)
    return output


def thresholds():
    cuts={}
    for case,(start,p,cap) in CASES.items():
        for rate,(q,f) in RATES.items():
            least=10*(p+2*f)
            assert feasible(least,p,cap,f) and not feasible(least-1,p,cap,f)
            assert not feasible(start,p,p+2*f-1,f) and feasible(start,p,p+2*f,f)
            assert feasible(start,p,820000,f)==(case=='small')
            assert target(start//100,start)==0
            assert target(start//100-1,start)==-1 and target(start//100+1,start)==1
            assert target(start//100,start-1)==1 and target(start//100,start+1)==-1
            cuts[case+'|'+rate]=least
    traps=[(620000,1000,50,37,836163),(620000,2000,600,499,742512),
           (620000,5000,32,31,633616),(3100000000,1000,4,3,4125070800),
           (3100000000,2000,32,31,3187212800),(3100000000,5000,32,31,3168080000)]
    for principal,q,num,den,expected in traps:
        assert credit(principal,num/den,q,0)==expected
        assert credit(principal,round(num/den,12),q,0)==expected-1
    scaled={}
    for name,(q,f) in RATES.items():
        ratio=1.0712345
        small=credit(620000,ratio,q,f)-620000-f
        large=credit(3100000000,ratio,q,f)-3100000000-f
        fixed_saved=4999*2*f
        remainder=large-5000*small-fixed_saved
        assert 0<remainder<5000 and large!=5000*small
        scaled[name]=dict(fixed_saved=fixed_saved,rounding_residual=remainder)
    return dict(cuts=cuts,precision_traps=traps,scaled_reconciliation=scaled,
                exact_one_percent_inclusive=True,scaled_forbidden_under_original_caps=True)


def challenges():
    def timed(d,r,asset=NAMES[0]):
        return d,d+25,r,asset,'time'
    def stop(d):
        return d,d+1,.85,NAMES[1],'stop'
    def compact(a):
        return {k:a[k] for k in ('n','net','blocked','funded','funded_change','budget_end','draw')}
    # A funded standard account becomes unaffordable when higher costs are applied.
    losses=[stop(744+i*6) for i in range(17)]
    ordinary=summarize(losses,'small','standard')
    expensive=summarize(losses,'small','higher')
    assert ordinary['funded']==17 and ordinary['budget_end'] is not None
    assert expensive['funded']==16 and expensive['budget_end'] is None
    assert expensive['blocked']==840 and expensive['funded_change']==-1770512
    assert expensive['best_row'] is expensive['best_month'] is None
    # Remove the first win. Both full and stripped calendars must recheck funding.
    full,sale,month=omitted([timed(0,1.5)]+losses,'small','higher')
    assert full['funded']==18 and full['net']<0 and full['draw']> -full['net']
    assert sale==month==expensive
    # The hypothetical final fivefold sale recovers losses only in a blocked path.
    blocked=summarize(losses[:16]+[timed(840,5.)],'small','higher')
    assert blocked['net']>0 and blocked['funded_change']<0
    assert blocked['budget_end'] is None and blocked['blocked']==840 and blocked['funded']==16
    none,ns,nm=omitted([stop(0),stop(6)],'small','higher')
    assert none==ns==nm
    left,right=timed(0,1.3),timed(744,1.3,NAMES[1])
    two,one,late=omitted([left,right],'small','standard')
    assert two['best_row']==0 and two['best_month']==8 and one==late
    assert one['n']==1 and one['by_asset']=={NAMES[1]:one['net']}
    cross=summarize([timed(738,1.3)],'small','standard')
    aug,sep=cross['months'][8],cross['months'][9]
    assert aug['n']==aug['closed']==0 and aug['held']==623100 and aug['cash']==7376900
    assert sep['held']==0 and sep['n']==1 and sep['closed']==cross['net'] and sep['spent']==0
    assert cross['best_month']==9
    return dict(standard_losses=compact(ordinary),higher_losses=compact(expensive),
                before_omission=compact(full),delete_early_win=compact(sale),
                delete_early_month=compact(month),unavailable_tail_gain=compact(blocked),
                no_positive_no_deletion=True,earliest_positive_wins_ties=True,
                monthly_carry=dict(aug=aug,sep=sep))
