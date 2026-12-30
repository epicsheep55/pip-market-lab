"""Read-only second implementation check, plus prespecified passive controls."""
import sys,json
from decimal import localcontext
from fractions import Fraction
from datetime import datetime,timedelta,timezone
from earlier import source,HERE,FIRST
from oracle import ASSETS,HOURS,CAPITAL
from synthetic_review import stream

def validate():
    original=json.loads((HERE/'earlier-ledger.json').read_bytes())
    bars,hashes=source(True)
    assert hashes==original['sha256'] and len(hashes)==175
    result={}
    for r in HOURS:
        raw=original['ledger'][r]
        row=original['result'][r]['20-1-switch']
        for fee in [0,10,20,50]:
            with localcontext() as ctx:
                ctx.prec=48
                cash,dd,daily,seq=stream(bars,r,fee,1,FIRST,'switch')
            stored=original['result'][r][f'{fee}-1-switch']
            assert len(seq)==stored['count'] and dd==stored['dd']
            assert cash==stored['ending'] and daily[364]-CAPITAL==stored['first365']
            assert daily[-1]-daily[364]==stored['later']
            if fee==20:
                assert seq==[(x['symbol'],x['end'],x['balance'],x['stop']) for x in raw]
        contribution={s:sum(x['net'] for x in raw if x['symbol']==s) for s in ASSETS}
        values=sorted(raw,key=lambda x:-x['net'])
        best=values[0]
        def fmt(i):return (datetime(2024,8,1,tzinfo=timezone.utc)+timedelta(hours=i)).isoformat()
        assert sum(contribution.values())==row['net']
        result[r]={'symbol_micro':contribution,
            'minus_ZEC':row['net']-contribution['ZEC'],
            'without_best':row['net']-best['net'],
            'best_symbol':best['symbol'],'best_entry':fmt(best['start']),
            'best_exit':fmt(best['end']),'best_net':best['net'],
            'exposure':row['held']/17520,'terminal_sales':sum(x['terminal_close'] for x in raw),
            'count':len(raw),'wins':row['wins'],'stops':row['stops']}
    for lag in [0,1]:
        ratios={s:Fraction(bars[s][-1][2],bars[s][FIRST+lag][0]) for s in ASSETS}
        f=Fraction(9980,10020)
        result['passive_delay_'+str(lag)]=dict(BTC=int(820000*ratios['BTC']*f)-820000,
            mean7=int(820000*sum(ratios.values())*f/7)-820000,cash=0)
    return result

if __name__=='__main__':
    q=validate()
    target=HERE/'independent.json'
    if '--save' in sys.argv:
        with target.open('x',encoding='utf8') as f:json.dump(q,f,indent=2)
    elif target.is_file():assert q==json.loads(target.read_bytes())
    print(json.dumps(q))
