"""Invented winning months followed by losses to exercise surplus and payment logic."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replica import *

def test():
    flat=Bar(*map(D,(100,100,100,100,1000000,100000000)))
    prices={t:flat for t in range(ORIGIN,STOP,HOUR)}
    dates={d:'SOL' for d in range(START,STOP-25*HOUR,48*HOUR)}
    for d in dates:
        p=D(130 if d < epoch('2025-11-01') else 87)
        prices[d+25*HOUR]=Bar(p,p,p,p,D(1000000),p*1000000)
    keep=trial({'SOL': prices},venue(),1,10,'retain',fixed=dates)
    paid=trial({'SOL': prices},venue(),1,10,'pay',fixed=dates)
    months=paid['months']
    assert len(months)==17 and months[-1][4]==0
    assert sum(z[4] for z in keep['months'])==0
    assert months[0][4]==months[1][4]==months[2][4]==4000
    assert any(z[3]<0 and z[4]>0 for z in months)
    assert any(z[3]<0 and z[4]==0 for z in months[:-1])
    assert any(0<z[4]<4000 for z in months)
    assert all(z[4]==0 or z[1]>=40000 for z in months)
    assert all(z[1]>=0 and z[2]>=0 for z in months)
    assert paid['sales'][0]==keep['sales'][0]
    after=epoch('2025-09-01')
    assert next(s for s in paid['sales'] if s[0]>=after)[8]<next(s for s in keep['sales'] if s[0]>=after)[8]
    for path in (paid,keep):
        assert sum(s[10] for s in path['sales'])==path['months'][-1][1]-40000+sum(m[4] for m in path['months'])
    payload=dict(example=digest(Path(__file__)), freeze=digest(HOME/'Frozen.json'), scope='Invented winning period then losses. No historical prices. Fixed dates isolate accounting.', full=sum(z[4]==4000 for z in months),partial=sum(0<z[4]<4000 for z in months),none=sum(z[4]==0 for z in months[:-1]),loss_month_with_payment=sum(z[4]>0 and z[3]<0 for z in months))
    print('Payment checks',save('DistributionExample.json',payload))
if __name__=='__main__':
    test()
