"""Artificial decimal paths designed to exercise the ledger. Never observed prices."""
from pathlib import Path
import sys,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from sessions import *
from decimal import Decimal as D
def invented():
    s=['day,symbol,close,split,dividend,pay']
    days=dates()
    split={('NVDA','2021-07-20'):4,('NVDA','2024-06-10'):10,('GOOGL','2022-07-18'):20}
    factor=[1,1,1]
    for i,d in enumerate(days):
        for j,sym in enumerate(['GOOGL','NVDA','SPY']):
            f=split.get((sym,d.isoformat()),1)
            factor[j]*=f
            amount=(D([130,64,281][j])+D(((i*(j+1))%561)*[3,4,5][j])/50+D(i*(j+1))/250)/factor[j]
            div=D(0)
            pay=''
            if i%[149,88,64][j]==0 or (d.isoformat()in('2014-12-31','2022-07-18','2026-12-28') and sym=='GOOGL'):
                div=D(['0.871','0.15','1.25'][j])/factor[j]
                if i%7 or d.isoformat()=='2026-12-28':
                    pay=(d+timedelta(days=[16,29,22][j])).isoformat()
            s.append(f'{d},{sym},{amount:f},{f},{div:f},{pay}')
    return ('\n'.join(s)+'\n').encode()
if __name__=='__main__':
    b=invented()
    p=Path(__file__).resolve().with_name('Synthetic.csv')
    if not p.exists():
        with p.open('xb')as h:h.write(b)
    if p.read_bytes()!=b:raise ValueError('changed input')
    print('synthetic fixture',len(dates()),hashlib.sha256(b).hexdigest())
