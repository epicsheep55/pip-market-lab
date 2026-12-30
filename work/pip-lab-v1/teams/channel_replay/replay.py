"""Independent PIP-115 hourly ledger, integral microdollars and exact rational conversions."""
from collections import namedtuple
from datetime import datetime,timezone
from fractions import Fraction
from itertools import product

ASSETS=('JUPUSDT','PYTHUSDT','RAYUSDT')
OMIT=('none',)+ASSETS
RULES=('hold','channel')
HR=3600
GRID=6*HR
WARM,BEGIN,MID,END=(int(datetime(y,m,1,tzinfo=timezone.utc).timestamp())
                    for y,m in ((2024,3),(2024,4),(2025,8),(2026,12)))
PERIODS=dict(full=(BEGIN,END),early=(BEGIN,MID),late=(MID,END))
START=8_000_000
P=620_000
OHLC=namedtuple('OHLC','open high low close')


def expect(test,why):
    if not test:
        raise ValueError('PIP-115 '+why)


def micros(lamports):
    owed=Fraction(60*lamports,1000)
    expect(owed.denominator==1,'fractional fee')
    return int(owed)


class Terms:
    def __init__(self,basis,lamports,deposit):
        self.rate=P*Fraction(10_000-basis,10_000)**2
        self.fee=micros(lamports)
        self.setup=micros(298*2575) if deposit else 0

    def convert(self,price=1,opening=1):
        # The acquired amount is never rounded at the intermediate price.
        return (self.rate.numerator*price)//(self.rate.denominator*opening)

    def proposal(self,cash,new):
        locked=self.setup if new else 0
        purchase=P+self.fee+locked
        mark=self.convert()
        checks=dict(eighty=purchase<=800_000,ten=10*purchase<=cash,
                    reverse=mark-2*self.fee>=Fraction(95*P,100),
                    floor=min(Fraction(97*P,100),mark)-self.fee>Fraction(85*purchase,100))
        return purchase,locked,tuple(k for k,v in checks.items() if not v)


COSTS={'standard':Terms(50,21000,True),'ceiling':Terms(50,50000,True),
       'stress':Terms(150,50000,True),'existing':Terms(50,21000,False),'free':Terms(0,0,False)}


def votes(tape,d):
    """Each test needs its own entire history. Neither has access to a D price."""
    six=[tape.get(t) for t in range(d-GRID,d,HR)]
    if None in six:
        return None,None
    close=six[-1].close
    ten=[tape.get(t) for t in range(d-66*HR,d-GRID,HR)]
    if None in ten:
        return None,None
    stop_channel=close<min(b.low for b in ten)
    older=[tape.get(t) for t in range(d-126*HR,d-66*HR,HR)]
    if None in older:
        return None,stop_channel
    return close>max(b.high for b in ten+older),stop_channel


def event_grid(tapes,start,end):
    return {d:{s:votes(tapes[s],d) for s in ASSETS} for d in range(start,end,GRID)}


def passive(tape,start,end,terms):
    debit,_,bad=terms.proposal(START,True)
    if bad:
        return START,'blocked'
    for t in range(start+HR,end,HR):
        if t not in tape:
            why='entry' if t==start+HR else 'exit' if t==end-HR else 'held'
            return None,why
    gross=terms.convert(tape[end-HR].open,tape[start+HR].open)
    return START-debit+gross-terms.fee,'priced'


def count(names):
    return dict.fromkeys(names.split(),0)


def replay(tapes,events,start,end,terms,kept,rule,passive_prices):
    expect(start%GRID==0 and end%GRID==0 and rule in RULES,'clock')
    cash=START
    paid=set()
    fees=locked=blocked=0
    ticket=lot=unknown=None
    exits=[]
    signals={s:sum(events[d][s][0] is True for d in events) for s in kept}
    gaps={s:sum(events[d][s][0] is None for d in events) for s in kept}
    choices=count('busy late idle selected frozen')
    labels=count('eighty ten reverse floor')
    selected=dict.fromkeys(kept,0)
    state=count('tied other_signals canceled purchases channel_tests channel_orders stop_orders gaps')
    for t in range(start,end,HR):
        boundary=t%GRID==0
        if unknown:
            choices['frozen']+=int(boundary)
            continue
        # Occupancy is determined before processing any sale at this open.
        if boundary:
            expect(ticket is None,'pending decision')
            if lot is not None:
                choices['busy']+=1
            elif t+97*HR>=end:
                choices['late']+=1
            else:
                offered=[s for s in kept if events[t][s][0] is True]
                if not offered:
                    choices['idle']+=1
                else:
                    choices['selected']+=1
                    state['tied']+=int(len(offered)>1)
                    state['other_signals']+=len(offered)-1
                    s=offered[0]
                    selected[s]+=1
                    debit,deposit,reasons=terms.proposal(cash,s not in paid)
                    if reasons:
                        blocked+=1
                        for cause in reasons:
                            labels[cause]+=1
                    else:
                        ticket=(s,t,debit,deposit)
        if ticket is not None:
            s,d,debit,deposit=ticket
            if t==d:
                continue
            expect(t==d+HR and lot is None,'purchase schedule')
            ticket=None
            quote=tapes[s].get(t)
            if quote is None:
                state['canceled']+=1
                continue
            paid.add(s)
            cash-=debit
            fees+=terms.fee
            locked+=deposit
            state['purchases']+=1
            expect(cash>=0,'funding')
            deadline=t+96*HR if rule=='hold' else end-HR
            lot=dict(symbol=s,decision=d,entry=t,price=quote.open,debit=debit,
                     deadline=deadline,reason='hold' if rule=='hold' else 'end',low=None)
        if lot is None:
            continue
        s=lot['symbol']
        quote=tapes[s].get(t)
        due=lot['deadline']==t
        expect(t<=lot['deadline'],'missed exit')
        if quote is None:
            unknown=dict(at=t,symbol=s,cause='exit' if due else 'held',decision=lot['decision'])
            continue
        if due:
            price=quote.open
            if lot['reason']=='stop':
                state['gaps']+=int(price<lot['low'])
                price=min(price,lot['low'])
            credit=terms.convert(price,lot['price'])-terms.fee
            cash+=credit
            fees+=terms.fee
            exits.append([s,lot['decision'],lot['entry'],t,lot['reason'],lot['debit'],credit,credit-lot['debit']])
            lot=None
            continue
        if rule=='channel' and boundary:
            state['channel_tests']+=1
            yes=events[t][s][1]
            if yes is None:
                unknown=dict(at=t,symbol=s,cause='history',decision=lot['decision'])
                continue
            if yes:
                state['channel_orders']+=1
                lot.update(deadline=t+HR,reason='channel')
        # The completed low may override a channel/fixed/terminal order for the same next open.
        if 100*(terms.convert(quote.low,lot['price'])-terms.fee)<=85*lot['debit']:
            state['stop_orders']+=1
            lot.update(deadline=t+HR,reason='stop',low=quote.low)
    expect(ticket is None and (lot is None)==(unknown is None),'terminal inventory')
    expect(sum(choices.values())==len(events),'decision reconciliation')
    expect(choices['selected']==blocked+state['purchases']+state['canceled']==sum(selected.values()),'order count')
    expect(state['purchases']==len(exits)+int(unknown is not None),'sales')
    expect(locked==len(paid)*terms.setup and fees==(state['purchases']+len(exits))*terms.fee,'charges')
    expect(cash==START+sum(v[-1] for v in exits)-(lot['debit'] if lot else 0),'cash')
    expect(cash==START+sum(v[6]+terms.fee for v in exits)-P*state['purchases']-fees-locked,'gross')
    expect(all(v[1]>u[3] for u,v in zip(exits,exits[1:])),'overlap')
    largest=max((v[7] for v in exits),default=None)
    terminal=None if unknown else cash
    record=dict(cash=terminal,sales=len(exits),positive=sum(v[-1]>0 for v in exits),
                stops=sum(v[4]=='stop' for v in exits),fees=fees,locked=locked,blocked=blocked,
                unresolved=unknown is not None,best=largest,ledger=exits,
                passive={s:passive_prices[s][0] for s in kept})
    info=dict(cash_after_debits=cash,unpriced=unknown,signals=signals,incomplete_history=gaps,
              selected=selected,decisions=choices,gate_failures=labels,flow=state,
              passive_status={s:passive_prices[s][1] for s in kept},
              duration_hours=sum((v[3]-v[2])//HR for v in exits),
              exits={why:sum(v[4]==why for v in exits) for why in ('stop','channel','hold','end')},
              without_best=None if unknown else cash-max(0,largest or 0))
    return record,info


def run(tapes):
    events=event_grid(tapes,BEGIN,END)
    results={}
    details={}
    for period,(start,end) in PERIODS.items():
        subset={t:v for t,v in events.items() if start<=t<end}
        for cost,terms in COSTS.items():
            passive_prices={s:passive(tapes[s],start,end,terms) for s in ASSETS}
            for rule,omit in product(RULES,OMIT):
                key='|'.join((rule,period,cost,omit))
                retained=[s for s in ASSETS if omit!=s]
                results[key],details[key]=replay(tapes,subset,start,end,terms,retained,rule,passive_prices)
    expect(len(results)==len(details)==120,'matrix size')
    return results,details
