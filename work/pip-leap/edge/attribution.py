"""Recalculate the corrected stress convention and decompose the original primary screen.
This script uses only the seven authorized USDT archives and our own saved primary ledger.
"""
from datetime import datetime,timedelta,timezone
from collections import defaultdict
from fractions import Fraction
from earlier import source,FIRST,HERE
from oracle import ASSETS,CAPITAL,G,value
import sys,json

PERIOD=730*24
START=datetime(2024,8,1,tzinfo=timezone.utc)
def stamp(k):return (START+timedelta(hours=k)).isoformat()

def corrected(rows,bars):
    # Entry and exit clocks do not depend on transaction costs or sizing.
    # Exit cash equals exactly one floor followed by the combined fixed charge.
    cash=CAPITAL
    peak=cash
    dd=0
    notes=[]
    marks=[CAPITAL]*PERIOD
    t=0
    exhausted=None
    for row in rows:
        start,end=row['start'],row['end']
        n=min(723662,cash//10-3065)
        if n<=0:
            exhausted=stamp(start)
            break
        assert (n+3065)*10<=cash and n+3065<=820000
        a=row['symbol']
        b=bars[a][FIRST+start][0]
        def gross(x):return (n*x*G.numerator)//(b*G.denominator)
        assert b==row['buy']
        sale=bars[a][FIRST+end-1][1] if row['stop'] else bars[a][FIRST+end][0]
        assert sale==row['sale']
        cash0=cash
        for j in range(t,start):marks[j]=cash
        for j in range(start,end):
            q=bars[a][FIRST+j][2]
            if row['stop'] and j==end-1:q=sale
            marks[j]=cash0-n+gross(q)-6129
        cash+=gross(sale)-n-6129
        assert cash>=0
        notes.append(dict(start=start,end=end,symbol=a,n=n,out=gross(sale),net=cash-cash0,cash=cash))
        t=end
    for j in range(t,PERIOD):marks[j]=cash
    for m in marks:
        peak=max(peak,m)
        dd=max(dd,peak-m)
    return dict(count=len(notes),wins=sum(q['net']>0 for q in notes),final=cash,net=cash-CAPITAL,
                first365=marks[365*24-1]-CAPITAL,later=cash-marks[365*24-1],drawdown=dd,
                next_unfundable=exhausted,first_stake=notes[0]['n'],last_stake=notes[-1]['n'],
                fixed_fees=len(notes)*6129,ledger=notes)

def leader(rows,bars,expected):
    # Attribute primary changes to individual close marks, preserving all original trades.
    curve=[0]*PERIOD
    cursor=0
    wallet=CAPITAL
    byasset=defaultdict(int)
    byhours=defaultdict(int)
    for row in rows:
        a=row['symbol']
        i,j=row['start'],row['end']
        n=row['stake']
        b=bars[a][FIRST+i][0]
        assert n==min(820000,wallet//10) and b==row['buy']
        for t in range(cursor,i):curve[t]=wallet-CAPITAL
        for t in range(i,j):
            q=bars[a][FIRST+t][2]
            if row['stop'] and t==j-1:q=bars[a][FIRST+t][1]
            curve[t]=wallet-CAPITAL+value(n,b,q,20)-n
        wallet+=row['net']
        assert wallet==row['balance']
        byasset[a]+=row['net']
        byhours[a]+=n*(j-i)
        cursor=j
    for t in range(cursor,PERIOD):curve[t]=wallet-CAPITAL
    assert curve[365*24-1]==expected['first365'] and curve[-1]==expected['net']
    cash_hours=sum(byhours.values())
    average=cash_hours//(PERIOD-1)
    rate=Fraction(9980,10020)
    start={s:bars[s][FIRST+1][0] for s in ASSETS}
    def change(s,t):return Fraction(bars[s][FIRST+t][2],start[s])*rate-1
    def basket(stake,t):
        return int(stake*sum(1+change(s,t) for s in ASSETS)/7)-stake
    def period_series(stake):
        high=0
        dd=0
        series=[0]
        for k in range(1,PERIOD):
            v=basket(stake,k)
            series.append(v)
            high=max(high,v)
            dd=max(dd,high-v)
        return series,dd
    full,full_dd=period_series(820000)
    scaled,scaled_dd=period_series(average)
    assert full[-1]==1406747
    def changes(vec):
        return dict(first365=vec[8759],later=vec[-1]-vec[8759],net=vec[-1])
    def compare(left,right):return [x-y for x,y in zip(left,right)]
    months={}
    prev=[0,0,0]
    for d in range(1,731):
        k=d*24-1
        if (START+timedelta(days=d)).day!=1:continue
        vec=[curve[k],full[k],scaled[k]]
        x,y,z=[a-b for a,b in zip(vec,prev)]
        months[stamp(k)[:7]]=dict(active=x,passive=y,scaled=z,excess=x-y,excess_scaled=x-z)
        prev=vec
    assert len(months)==24
    contrib={s:float(820000*change(s,PERIOD-1)/7) for s in ASSETS}
    small={s:float(average*change(s,PERIOD-1)/7) for s in ASSETS}
    symbol={s:dict(active=byasset[s],passive=contrib[s],scaled=small[s],excess=byasset[s]-contrib[s],
                   excess_scaled=byasset[s]-small[s],principal_hours=byhours[s]) for s in ASSETS}
    no_zec={k:sum(v[k] for s,v in symbol.items() if s!='ZEC')
            for k in ('active','passive','scaled','excess','excess_scaled')}
    best_month=max(months,key=lambda m:months[m]['active'])
    top_excess=max(months,key=lambda m:months[m]['excess_scaled'])
    return dict(active=changes(curve),passive=changes(full),scaled=changes(scaled),passive_dd=full_dd,scaled_dd=scaled_dd,
        excess=changes(compare(curve,full)),excess_scaled=changes(compare(curve,scaled)),
        principal_hours=cash_hours,passive_hours=PERIOD-1,average_stake=average,
        monthly=months,symbols=symbol,excluding_ZEC=no_zec,
        positive_months={k:sum(y[k]>0 for y in months.values()) for k in ('active','passive','scaled','excess','excess_scaled')},
        best_month=best_month,without_best_month=curve[-1]-months[best_month]['active'],
        best_scaled_excess_month=top_excess,
        without_best_scaled_excess_month=curve[-1]-scaled[-1]-months[top_excess]['excess_scaled'],
        active_without_best_minus_scaled=curve[-1]-scaled[-1]-expected['best'],
        matched_low=expected['matched_low'],matched_close=expected['matched_close'])

if __name__=='__main__':
    original=json.loads((HERE/'earlier-ledger.json').read_bytes())
    bars,manifest=source(True)
    assert manifest==original['sha256'] and len(manifest)==175
    correction={r:corrected(rows,bars) for r,rows in original['ledger'].items()}
    attr=leader(original['ledger']['RELATIVE'],bars,original['result']['RELATIVE']['20-1-switch'])
    result=dict(corrected_stress=correction,leader=attr)
    target=HERE/'attribution.json'
    if '--save' in sys.argv:
        with target.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    elif target.is_file():assert json.loads(target.read_bytes())==result
    for v in correction.values():del v['ledger']
    print(json.dumps(result))
