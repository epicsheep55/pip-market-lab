"""PIP-178 independent hand-set clocks. No lead or archived prices used here."""
from datetime import date, datetime, timezone, timedelta
from fractions import Fraction as F
from pathlib import Path
from hashlib import sha256
import json

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
OLD=ROOT/'../../three_places'
NAMES=('BNB','BTC','ETH')
START=8000000
STAKE=620000
COSTS={'standard': (F(499,500),6200),'stress':(F(199,200),12400)}
EPOCH=date(1970,1,1)


def hashfile(path):
    return sha256(path.read_bytes()).hexdigest()


def save(name,data):
    target=HERE/name
    content=json.dumps(data,indent=2,sort_keys=True)+'\n'
    if target.exists():
        assert target.read_text(encoding='utf-8')==content
    else:
        with target.open('x',encoding='utf-8',newline='\n') as f:
            f.write(content)


def days(first,last):
    a,b=map(date.fromisoformat,(first,last))
    return [a+timedelta(days=i) for i in range((b-a).days+1)]


def price(entry,exit,cost):
    rate,reserve=COSTS[cost]
    sale=F(STAKE*exit,entry)
    proceeds=int(sale*rate*rate)
    return {'net':proceeds-STAKE-reserve,'gross':int(sale)-STAKE,'credit':proceeds,
            'costs':int(sale)-proceeds+reserve,'stake':STAKE,'fixed':reserve}


def tests():
    cases=[]
    def add(name,first,last,edits,expected,denials=0,mode='Wait',cases_cost=('standard','stress'),enforce=False):
        # format is ticker/date/open/low/close with high implicitly max(open,close)
        # expected sequence is ticker/entry/exit/reason. Non-edited prices are 10000.
        for cost in cases_cost:
            cases.append(dict(name=name,first=first,last=last,cost=cost,mode=mode,edits=edits,
                              sales=expected,denied=denials,enforce=enforce))
    A,B,C=NAMES
    j='2024-01-01'
    m='2024-03-01'
    x=[(A,j,10000,8500,10500),(C,j,10000,8400,9000),(B,'2024-01-31',8500,8000,10500),
       (A,m,10000,8500,12000),(B,m,10000,9500,12500),(C,m,10000,8000,11500)]
    first=[(A,j,j,'stop'),(C,j,j,'stop'),(B,j,'2024-01-31','gap')]
    add('first_and_last_january_day',j,m,x,first+[(A,m,m,'stop'),(C,m,m,'stop'),(B,m,m,'end')])
    add('once_no_return',j,m,x,first,mode='Once')
    add('hold_no_stop',j,m,x,[(n,j,m,'end') for n in NAMES],mode='Hold')
    d,f,a='2023-12-04','2024-02-01','2024-04-01'
    add('december_rollover_and_leap_day','2023-12-01',a,
        [(A,'2023-12-31',8450,8400,10000),(B,j,10000,8500,10000),(C,f,8400,8200,10000),
         (A,'2024-02-29',10000,8300,10500),(B,m,10000,8500,11000),(A,a,10000,8500,14000)],
        [(A,d,'2023-12-31','gap'),(B,d,j,'stop'),(C,d,f,'gap'),(A,f,'2024-02-29','stop'),
         (B,m,m,'stop'),(A,a,a,'stop'),(C,a,a,'end')])
    add('ordinary_february','2025-02-01','2025-04-01',
        [(n,'2025-02-28',10000,8500,10000) for n in NAMES],
        [(n,'2025-02-03','2025-02-28','stop') for n in NAMES]+[(n,'2025-04-01','2025-04-01','end') for n in NAMES])
    add('terminal_gap_low_then_close',j,'2024-01-02',
        [(C,'2024-01-02',8499,8100,13000),(B,'2024-01-02',8501,8300,11000),(A,'2024-01-02',9800,9000,10112)],
        [(C,j,'2024-01-02','gap'),(B,j,'2024-01-02','stop'),(A,j,'2024-01-02','end')])
    add('fractional_stop_and_rounding',j,'2024-01-03',
        [(A,j,10001,8501,13000),(A,'2024-01-02',10000,8500,12500),
         (B,j,10003,9000,10004),(B,'2024-01-03',12003,10000,14957),
         (C,j,10007,9999,10011),(C,'2024-01-03',12389,12000,15697)],
        [(A,j,'2024-01-02','stop'),(B,j,'2024-01-03','end'),(C,j,'2024-01-03','end')])
    gaps=[(n,j,'2024-01-02','gap') for n in NAMES]
    add('denied_and_retry_monthly',j,'2024-05-10',[(n,'2024-01-02',1,1,10000) for n in NAMES],gaps,9)
    add('opening_gap_before_readmission',j,'2024-04-01',
        [(n,'2024-01-02',1,1,10000) for n in (A,B)]+[(C,m,1,1,10000)],
        gaps[:2]+[(C,j,m,'gap')],4)
    add('same_day_low_after_readmission',j,m,
        [(n,'2024-01-02',1,1,10000) for n in (A,B)]+[(C,m,10000,1,10000)],
        gaps[:2]+[(C,j,m,'stop'),(A,m,m,'end'),(B,m,m,'end')])
    mid=[(n,'2024-01-02',950,950,10000) for n in NAMES]
    add('same_prices_standard_admits',j,m,mid,gaps+[(n,m,m,'end') for n in NAMES],cases_cost=('standard',))
    add('same_prices_stress_refuses',j,m,mid,gaps,3,cases_cost=('stress',))
    add('reference_minimum',j,m,[],[],9,enforce=True)
    add('no_new_year_reset','2023-12-29','2025-01-03',
        [(n,'2024-12-31',30000,29000,50000) for n in NAMES]+
        [(n,'2025-01-03',12000,11000,11999) for n in NAMES],
        [(n,j,'2025-01-03','end') for n in NAMES])
    return cases


if __name__=='__main__':
    save('Fixtures.json',tests())
    receipt=HERE/'FixtureReceipt.json'
    if not receipt.exists():
        save('FixtureReceipt.json',dict(utc=datetime.now(timezone.utc).isoformat(),task='PIP-178',
             examples=len(tests()),sha256={k:hashfile(HERE/k) for k in
                    ('fixtures.py','Fixtures.json','../Plan.md','../Freeze.json')}))
    print(receipt.read_text(encoding='utf-8'))
