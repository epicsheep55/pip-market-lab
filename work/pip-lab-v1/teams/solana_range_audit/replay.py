"""Independent one-hour clock, one open position, exact integer account debits."""
from pathlib import Path
from types import SimpleNamespace
from collections import Counter
import runpy
HERE=Path(__file__).resolve().parent
b=SimpleNamespace(**runpy.run_path(str(HERE/'bars.py')))
SYMS=b.SYMBOLS
HOUR=3600
DOLLAR=100_000_000_000
MICRO=DOLLAR//1_000_000
INITIAL=8*DOLLAR
PRINCIPAL=620_000*MICRO
TICKET=800_000*MICRO
# At 61.29 USD per SOL, one lamport is 6,129 ledger units.
FEE=6129*50_000
SETUP=6129*754_475
CASES={'standard':(9950,FEE,SETUP),'existing':(9950,FEE,0),
       'free':(10000,0,0),'stress':(9850,FEE,SETUP)}
ROSTERS={'all':SYMS}|{'minus_'+s:tuple(k for k in SYMS if k!=s)for s in SYMS}
RULES=('recovery','continuation')
A,M,Z=(b.utc(x)for x in ('2024-04-01','2025-08-01','2026-12-01'))
WINDOWS={'continuous':(A,Z),'first':(A,M),'second':(M,Z)}
CASES_REQUIRED=('standard','stress')
def gross(entry,mark,retained):
    # Floor once after both sides. Neither the quantity nor its purchase is truncated.
    return (620_000*mark*retained**2//(entry*10000**2))*MICRO
def enter_ok(cash,debit,fee,roundtrip):
    return (debit<=min(TICKET,cash) and cash>=10*debit
            and 100*(roundtrip-2*fee)>=95*PRINCIPAL
            and min(97*PRINCIPAL,100*roundtrip)-100*fee>85*debit)
def triggered(mark,fee,debit):
    return 100*(mark-fee)<=85*debit
def signal(g,i):
    if i<25 or 0 in g.c[i-25:i]:return 'missing'
    lo=min(g.l[i-25:i-1])
    hi=max(g.h[i-25:i-1])
    close=g.c[i-1]
    if g.l[i-1]<lo<close<=hi:return 'recovery'
    if close>hi:return 'continuation'
    return 'none'
def tape(data):
    n={len(data[s])for s in SYMS}
    b.need(len(n)==1,'clocks differ')
    return {i:{s:signal(data[s],i)for s in SYMS} for i in range(0,n.pop(),6)}
def frequencies(signals,start,end):
    return {s:dict(Counter(v[s]for i,v in signals.items()if start<=i<end)) for s in SYMS}

def simulate(data,signals,start,end,case,rule,roster,origin=b.START):
    """Indices are hours from the start of the complete input clock."""
    b.need(origin%(6*HOUR)==0 and start%6==0 and end>start+2 and end<=len(data[SYMS[0]]))
    passive=rule=='passive'
    b.need(case in CASES and ((passive and roster in SYMS) or (rule in RULES and roster in ROSTERS)))
    retained,fee,deposit=CASES[case]
    same=gross(1,1,retained)
    flags=dict(frozen=0,occupied=0,late=0,quiet=0,selected=0)
    gate=dict(tested=0,passed=0,blocked=0,missing_fill=0)
    cash=INITIAL
    held=None
    pending=None
    bought=set()
    status='resolved'
    trades=[]
    when=lambda i:origin+HOUR*i
    def choose(i):
        if passive:return roster
        return next((s for s in ROSTERS[roster]if signals[i][s]==rule),None)

    for i in range(start,end):
        # Clock operations at a shared timestamp occur in this order.
        # Choices are settled before the due open, including missing exits.
        if (passive and i==start)or(not passive and i%6==0):
            if status!='resolved':key='frozen'
            elif held is not None:key='occupied'
            elif not passive and i+49>=end:key='late'
            elif (name:=choose(i)) is None:key='quiet'
            else:
                key='selected'
                gate['tested']+=1
                lock=deposit if name not in bought else 0
                cost=PRINCIPAL+fee+lock
                if enter_ok(cash,cost,fee,same):
                    gate['passed']+=1
                    pending=(name,i+1,cost,lock)
                else:
                    gate['blocked']+=1
                    if passive:status='entry_blocked'
            flags[key]+=1
        if status!='resolved':continue
        if pending is not None and pending[1]==i:
            name,_,cost,lock=pending
            pending=None
            price=data[name].o[i]
            if not price:
                gate['missing_fill']+=1
                if passive:status='entry_missing'
                continue
            cash-=cost
            bought.add(name)
            held=dict(symbol=name,decision=when(i-1),entry=when(i),entry_price=price,
                      deposit=lock,debit=cost,exit=None,exit_price=None,gross=None,net=None,
                      duration=None,reason=None)
            trades.append(held)
            limit=end-1 if passive else i+48
            cap=0
        if held is None:continue
        bar=data[held['symbol']]
        if i==limit:
            spot=bar.o[i]
            if not spot:
                held['reason']='exit_missing'
                status='unresolved'
                continue
            px=min(spot,cap) if cap else spot
            sales=gross(held['entry_price'],px,retained)
            cash+=sales-fee
            held.update(exit=when(i),exit_price=px,gross=sales,net=sales-fee-held['debit'],
                        duration=(when(i)-held['entry'])//HOUR,
                        reason='passive' if passive else ('stop' if cap else 'time'))
            held=None
        elif not bar.l[i]:
            held['reason']='held_missing'
            status='unresolved'
        elif not passive and triggered(gross(held['entry_price'],bar.l[i],retained),fee,held['debit']):
            cap=bar.l[i]
            limit=i+1

    b.need(pending is None and (held is None)==(status!='unresolved'),'unfinished clock')
    done=[t for t in trades if t['gross'] is not None]
    sales=sum(t['gross']for t in done)
    principal=PRINCIPAL*len(trades)
    fees=fee*(len(trades)+len(done))
    deposits=deposit*len(bought)
    b.need(cash==INITIAL+sales-principal-fees-deposits,'cash identity')
    b.need(cash==INITIAL+sum(t['net'] if t['net'] is not None else -t['debit'] for t in trades),'booking identity')
    b.need(gate['passed']+gate['blocked']==gate['tested']==flags['selected'])
    b.need(gate['passed']-gate['missing_fill']==len(trades))
    b.need(sum(flags.values())==(1 if passive else len(range(start,end,6))))
    resolved=status=='resolved'
    net=cash-INITIAL if resolved else None
    best=max([0]+[t['net']for t in done])
    grosswin=max([0]+[t['gross']-PRINCIPAL for t in done])
    return dict(cash=cash,closing=cash if resolved else None,net=net,status=status,fees=fees,
                deposits=deposits,principal=principal,sales=sales,bought=len(trades),sold=len(done),
                wins=sum(t['net']>0 for t in done),stops=sum(t['reason']=='stop'for t in done),
                duration_hours=sum(t['duration']for t in done),enough_sales=len(done)>=100,
                without_best=net-best if resolved else None,without_best_gross=net-grosswin if resolved else None,
                decisions=flags,funding_gates=gate,trades=trades)

def cases(data,signals,windows=WINDOWS,origin=b.START):
    for win,(start,stop) in windows.items():
        b.need((start-origin)%HOUR==(stop-origin)%HOUR==0)
        a,z=(start-origin)//HOUR,(stop-origin)//HOUR
        for case in CASES:
            for rule in RULES:
                for roster in ROSTERS:
                    yield 'accounts','/'.join((win,case,rule,roster)),simulate(data,signals,a,z,case,rule,roster,origin)
            for s in SYMS:
                yield 'passives','/'.join((win,case,s)),simulate(data,signals,a,z,case,'passive',s,origin)

def checks(records):
    active=records['accounts']
    bets=records['passives']
    enough=active['continuous/standard/recovery/all']['sold']>=100
    comparisons={}
    omissions={}
    concentration={}
    for case in CASES_REQUIRED:
        for win in WINDOWS:
            prefix=win+'/'+case
            net=active[prefix+'/recovery/all']['net']
            other=[active[prefix+'/continuation/all']['net']]+[bets[prefix+'/'+s]['net']for s in SYMS]
            comparisons[prefix]=(net is not None and net>0 and all(v is not None and v<net for v in other))
        for s in SYMS:
            key='minus_'+s
            val=active['continuous/'+case+'/recovery/'+key]['net']
            omissions[case+'/'+key]=val is not None and val>0
        row=active['continuous/'+case+'/recovery/all']
        concentration[case]=all(row[k] is not None and row[k]>0 for k in ('without_best','without_best_gross'))
    return dict(sales_floor=enough,comparisons=comparisons,omissions=omissions,
                concentration=concentration,favorable=bool(enough and all(comparisons.values())
                and all(omissions.values()) and all(concentration.values())))

def contribution(path):
    out={}
    for s in SYMS:
        trips=[r for r in path['trades']if r['symbol']==s]
        paid=[r for r in trips if r['net'] is not None]
        out[s]=dict(bought=len(trips),sold=len(paid),priced_net=sum(r['net']for r in paid),
                    unpriced_debit=sum(r['debit']for r in trips if r['net'] is None),
                    resolved_net=sum(r['net'] for r in paid) if len(paid)==len(trips) else None)
    b.need(sum(y['priced_net']-y['unpriced_debit']for y in out.values())==path['cash']-INITIAL)
    return out
