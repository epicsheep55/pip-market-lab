"""Additional what-if prices. Never replace the fixed assumption in a frozen trial."""
import native as n
import geometry as g
from decimal import Decimal as D
def cases(rate):
    p=D(str(rate))
    n.ok(0<p<100000 and p.is_finite(),'rate')
    if D('.42')+D('.00505')*p>D('.8'):return None
    return {i:{j:{str(fee):g.values(i,j,fee,str(p))for fee in (50000,21000,5000)}
                      for j in ('two','token','bridge','existing')}for i in ('spl','ext')}
def report():
    values=[]
    for i in range(4):
        f=n.ROOT/f'event-{i}.json'
        if not f.exists():continue
        x=n.read(f.name)
        if 'sol'not in x:continue
        t=x['at'];rate=x['sol']
        n.ok(t==n.stamp('2026-12-25T18')+i*6*n.H and x['bars'][-2][0]==t-n.S and x['bars'][-2][1][3]==rate,'unverified mark')
        values.append(dict(index=i,t=t,rate=rate,bounds=cases(rate)))
    return values

