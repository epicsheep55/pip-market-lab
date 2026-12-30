"""Invented controls only. --seal fixes method and original source references."""
from pathlib import Path
import sys
from fractions import Fraction
from itertools import combinations
sys.path.insert(0,str(Path(__file__).resolve().parent))
import run
import ledger
import archive as a


def anchors():
    columns=[[100.]*200 for _ in range(4)]
    o,h,l,c=columns
    h[0]=c[0]=120.
    h[167]=c[167]=101.
    d=a.DAY*7
    check=a.daily(columns,168,d)
    assert check['rise'] is True and check['open']==100 and check['first']==0 and check['last']==167*a.H
    for offset in range(168,200):
        c[offset]=0
    assert a.daily(columns,168,d)==check
    c[167]=100
    assert a.daily(columns,168,d)['rise'] is False
    c[167]=99
    l[167]=99
    assert a.daily(columns,168,d)['rise'] is False
    for idx in range(168):
        held=o[idx]
        o[idx]=0
        assert a.daily(columns,168,d)['rise'] is None
        o[idx]=held
    return dict(exclusions=168,prior_open=True)


class Synthetic:
    def __init__(self):
        self.start=0
        self.bars={'A':([100]*200,[100]*200,[100]*200,[100]*200)}

    def index(self,t):
        return t//a.H


def exits():
    x=Synthetic()
    o,h,l,c=x.bars['A']
    l[13]=1
    assert ledger.show(x,'A',0,12)==('time',13*a.H,1.)
    l[12]=85
    assert ledger.show(x,'A',0,12)==('stop',12*a.H,.85)
    o[12]=67
    assert ledger.show(x,'A',0,12)==('stop',12*a.H,.67)
    o[12]=0
    assert ledger.show(x,'A',0,12)==('unresolved',12*a.H,None)
    l[1]=85
    assert ledger.show(x,'A',0,12)==('stop',a.H,.85)
    o[1]=0
    assert ledger.show(x,'A',0,12)==('canceled',a.H,None)
    assert ledger.change(420000,25/14,'standard')==320803
    assert ledger.change(420000,round(25/14,12),'standard')==320802
    return dict(adverse=True,full_precision=True)


def entry(i,ratio=1.,rise=True,name='A',status='closed',principal=620000):
    t=i*24*a.H
    return (t,name,principal,status,rise,'stop' if ratio==.85 else 'time',t+13*a.H,ratio)


def cases():
    values=[entry(0,1.2,False),entry(1,1.3),entry(2,.85),entry(3,1.1,name='B'),
            entry(4,1.,principal=420000),entry(33,.88,False)]
    m=ledger.matched(values)
    assert m['groups']==4 and m['mixed']==1
    amounts=[ledger.change(v[2],v[-1],'standard') for v in values]
    exact=sum(Fraction(sum(y),3) for y in combinations(amounts[:3],2))+sum(amounts[3:5])
    assert Fraction(*m['expected'])==exact
    no_mixed=ledger.matched(values[3:])
    assert no_mixed['mixed']==0
    assert Fraction(*no_mixed['expected'])==sum(amounts[3:5])
    a1=ledger.account(values,'standard','B')
    assert a1['sales']==4 and a1['reference_sales']==1 and a1['reference_net']==amounts[3]
    assert a1['without_best']==sum(amounts[2:5])
    by_loss=ledger.account([entry(0,.85)],'standard','A')
    assert by_loss['net']==by_loss['without_best'] and by_loss['best']<0
    n=ledger.account([],'standard','A')
    assert n['without_best'] is None and n['net']==0
    return dict(exact=[exact.numerator,exact.denominator],mixed=m['mixed'])


def funding():
    for name,due in (('standard',6262000),('stress',6324000)):
        assert ledger.fits(620000,due,name)
        assert not ledger.fits(620000,due-1,name)
        assert not ledger.fits(410000,a.START,name)
    stops=[entry(k,.85) for k in range(17)]
    stressed=ledger.account(stops,'stress','A')
    assert stressed['sales']==16 and stressed['net'] is None and stressed['reason']=='budget'
    assert stressed['closed_net']+a.START==6229488 and stressed['arithmetic']==-17*110657
    rest=stops+[entry(17,2.,False),entry(18,.85),entry(19,2.)]
    actual=ledger.account(rest,'standard','A')
    assert actual['sales']==18 and actual['reason']=='budget' and actual['failed']==19*a.DAY
    assert actual['closed_net']+a.START==6176492
    return dict(stress_blocked=17,standard_blocked=20)


def missing():
    rows=[entry(0,rise=False),entry(1,status='canceled'),entry(2),entry(3,status='unresolved')]
    e=ledger.account(rows,'standard','A')
    assert e['sales']==1 and e['reason']=='unresolved' and e['net'] is None
    assert ledger.matched(rows)['strata'][0][3:5]==[2,1]
    assert ledger.account(rows[:3]+[entry(3,rise=False,status='unresolved')],'standard','A')['net']==-8678
    absent=ledger.account([entry(0,rise=None),entry(1)],'standard','A')
    assert absent['net'] is None and absent['reason']=='history' and absent['sales']==0
    return dict(no_fabrication=True)


def main():
    a.environment()
    assert sys.argv[1:] in ([],['--seal'])
    before=run.method()
    proof={fn.__name__:fn() for fn in (anchors,exits,cases,funding,missing)}
    assert before==run.method()
    print('Synthetic checks',a.digest(a.pack(proof)))
    if sys.argv[1:]:
        seal=a.record('Seal.json',dict(method=before,proof=proof,stage='original outcomes known, before new gate or price'))
        run.check(seal)
        print('Seal',seal)


if __name__=='__main__':
    main()
