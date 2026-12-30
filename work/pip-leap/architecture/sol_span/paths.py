"""Gross movement cross-check. Bar cells 1 to 43 are all actual 20-minute candles."""
from stored import *
def assembled(row):
    need(len(row)==288)
    if any(x is None for x in row[27:234]):return None
    cells=[row[27]]
    for i in range(28,200,4):
        group=row[i:i+4]
        cells.append((group[0][0],max(x[1]for x in group),min(x[2]for x in group),group[-1][3]))
    cells.extend(row[200:234])
    need(len(cells)==78)
    return [dict(zip('ohlc',x,strict=True))for x in cells]
def realized(days,count):
    s=Counter()
    for _,doc in days:
        if not doc:continue
        v=doc[0]['c']
        for row in doc[1:count+1]:
            if row['l']*100<=85*v:
                s['stop']+=1;break
            if row['h']*100>=115*v:
                s['target']+=1;s['green']+=1;break
        else:
            s['close']+=1;s['green']+=doc[count]['c']>v
        s['n']+=1
    return {k:s[k]for k in ('n','close','stop','target','green')}
def mc(rows):
    need(len(rows)==N)
    docs=[((DAY0+timedelta(days=i)).isoformat(),assembled(rows[i]))for i in range(N-84,N)]
    train,test=docs[:60],docs[60:]
    need(train[-1][0]=='2026-11-30'and test[0][0]=='2026-12-01')
    complete=sum(doc is not None for _,doc in train)
    r=dict(training=complete,planned=60,following=24,mc={})
    for n in (1,43):
        r[str(n)]=dict(training=realized(train,n),following=realized(test,n))
    if complete<60:return r
    src=engine();bars=src.build_pool(train)
    for n in (1,43):
        z=src.simulate(bars,100.,85.,115.,0,n,replays=10000,seed=19,window=0)
        r['mc'][str(n)]={k:z[k]for k in ('seed','window','bars_left','replays','p_target','p_stop','p_neither','p_green','p5_close','median_close','p95_close')}
    return r
