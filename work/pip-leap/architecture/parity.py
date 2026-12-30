"""Check our own formulas against later discovery trades without importing the team engines."""
from replay import *
from pathlib import Path
def history(source):
    result={s:{}for s in COINS}
    for s in COINS:
        for stamp in (1787763600,1791363600,1794963600):
            data=json.loads((source/f'{stamp}-{s}.json').read_bytes())
            require(data['parameters']['symbol']==s+'USDT')
            for r in data['bars']:
                t=int(r[0])//1000
                require(t not in result[s] and r[6]<(1000*data['when']))
                result[s][t]=Bar(t,*map(float,r[1:5]),float(r[7]),int(r[8]))
    return result
def parity():
    rows=history(ROOT.parent.parent/'pip-market-qa'/'prior')
    detail=json.loads((ROOT.parent/'director'/'nominees.json').read_bytes())
    output=[]
    for nominee in detail['nominees']:
        r=nominee['id']
        spans=[(1783,2335,'validation'),(2335,2887,'last')]if r in EDGE else [(224,2906,'overall')]
        for num,(p,q,period)in enumerate(spans,1):
            start,stop=(1787763600+DELTA*i for i in (p,q))
            warm=start-224*DELTA
            source={a:{k:v for k,v in rows[a].items()if warm<=k<stop}for a in COINS}
            sub=Tape(source,warm,start,stop)
            runs=events(sub,r,0)
            gains=[];bal=OPENING
            for e in runs:
                buy=sub.opening(e.s,e.enter)
                sell=exit_price(sub,e,e.s) if e.leave!=sub.n or e.reason=='low'else px(rows[e.s][stop].o)
                if r in EDGE:
                    ticket=min(bal//10,723662)
                    profit=sale(ticket,buy,sell,F('.998'))-ticket
                else:
                    profit=723662*(sell*.998/buy-1)
                gains.append(profit)
                bal+=profit
            outcome=round(sum(gains)/1e6,6)
            target=nominee['low'][num]if r in EDGE else [nominee['sales'],nominee['low_usd']]
            output.append([r,period,len(runs),outcome,target])
    return output
if __name__=='__main__':print(parity())
