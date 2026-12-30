"""Paired, descriptive comparisons. Read only the seven original USDT archives."""
from fractions import Fraction
from statistics import stdev
from random import Random
from earlier import source,HERE,FIRST
from oracle import ASSETS,CAPITAL
import sys,json

def compare():
    src=json.loads((HERE/'earlier-ledger.json').read_bytes())
    own=json.loads((HERE/'attribution.json').read_bytes())
    bars,manifest=source(True)
    assert src['sha256']==manifest
    rows=src['ledger']['RELATIVE']
    j=0
    hz=[]
    marks=[]
    for d in range(1,731):
        # A scheduled sale at the opening boundary follows the previous closing mark.
        t=d*24-1
        while j<len(rows) and rows[j]['end']<=t:j+=1
        q=rows[j-1]['balance'] if j else CAPITAL
        if j<len(rows) and rows[j]['start']<=t:
            v=rows[j]
            low=v['end']==t+1 and v['stop']
            x=bars[v['symbol']][FIRST+t][1 if low else 2]
            q+=v['stake']*x*499//(v['buy']*501)-v['stake']
        marks.append(q-CAPITAL)
        hz.append(sum(Fraction(bars[s][FIRST+t][2],bars[s][FIRST+1][0]) for s in ASSETS)*Fraction(499,501*7))
    assert marks[-1]==1323165 and marks[364]==359018
    def changes(x):return [a-b for a,b in zip(x,[0]+x)]
    def basket(n):return [int(v*n)-n for v in hz]
    risky=changes(marks)
    full=changes(basket(820000))
    scaled=changes(basket(own['leader']['average_stake']))
    equal_vol_size=int(820000*stdev(risky)/stdev(full))
    assert 0<equal_vol_size<=820000
    vol=changes(basket(equal_vol_size))
    assert sum(scaled)==913811 and sum(full)==1406747
    pool={'leader':risky,'full_excess':[a-b for a,b in zip(risky,full)],
          'scaled_excess':[a-b for a,b in zip(risky,scaled)],
          'vol_excess':[a-b for a,b in zip(risky,vol)]}
    draws={k:[] for k in pool}
    blocks={}
    for k,v in pool.items():
        v=v+v[:6]
        blocks[k]=([sum(v[i:i+7]) for i in range(730)],[sum(v[i:i+2]) for i in range(730)])
    rng=Random(2602)
    for _ in range(10000):
        idx=[rng.randrange(730) for j in range(105)]
        for k,(w,z) in blocks.items():
            draws[k].append(sum(w[i] for i in idx[:104])+z[idx[-1]])
    report={}
    for k,v in pool.items():
        u=sorted(draws[k])
        report[k]=dict(first365=sum(v[:365]),last365=sum(v[365:]),total=sum(v),
                       p_interval=[u[62],u[9937]],days_above=sum(x>0 for x in v))
    assert report['leader']['p_interval']==src['result']['RELATIVE']['20-1-switch']['interval'][0]
    report['volatility']=dict(leader_daily_sd=stdev(risky),passive_daily_sd=stdev(full),scaled_daily_sd=stdev(scaled),
                     vol_daily_sd=stdev(vol),equal_vol_size=equal_vol_size,equal_vol_net=sum(vol))
    return report

if __name__=='__main__':
    result=compare()
    path=HERE/'paired.json'
    if '--save' in sys.argv:
        with path.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
    elif path.is_file():
        assert json.loads(path.read_bytes())==result
    print(json.dumps(result))
