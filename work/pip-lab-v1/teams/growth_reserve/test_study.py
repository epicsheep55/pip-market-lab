"""Synthetic cash, fee, exit, settlement and recovery counterexamples."""
from datetime import date
from study import Ledger, Fall, preview, ZERO, ONE, BASE, D, require, EPS

def rejects(fn):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError('expected rejection')

def run():
    day=date(2020,1,1)
    a=Ledger('Split','Base')
    a.cash+=D(8000)
    a.pnl['SPY']+=D(8000)
    require(a.transfer()==2000 and a.locked==a.surplus==1000 and a.cash==46000,'first high')
    a.cash-=D(12000)
    a.pnl['ETH']-=D(12000)
    require(a.transfer()==0 and a.cash==34000 and a.locked==1000,'no replenishment')
    a.cash+=D(12000)
    a.pnl['ETH']+=D(12000)
    require(a.transfer()==0 and a.h==48000,'recovery reswept')
    a.cash+=D('1000.03')
    a.pnl['ETH']+=D('1000.03')
    require(a.transfer()==D('500.01') and a.locked==1250 and a.surplus==D('1250.01'),
            'odd cent or new high')
    a.buy('Core',D(500),a.surplus,day)
    a.sell('Core',D(250))
    a.settle()
    require(a.locked==1250 and a.cash==D('46500.02') and a.surplus<625,
            'Core SPY loss charged to cash')
    require(a.distribute(D(47000))==0,'locked investment policy paid cash')
    a.mark(dict.fromkeys(a.qty,ONE))
    a.locked+=D('.01')
    rejects(lambda:a.mark(dict.fromkeys(a.qty,ONE)))
    b=Ledger('Pay','Base')
    b.pnl['BTC']=D(24000)
    b.cash+=D(24000)
    require(b.transfer()==10000 and b.locked==5000 and b.surplus==5000,'pay funding')
    require(b.distribute(D(39999))==0 and b.distribute(D('40011.257'))==D('11.25'),'payment floor')
    require(b.distribute(D(60000))==4000 and b.distribute(D(60000))==D('988.75') and
            b.distribute(D(60000))==0 and b.locked==5000,'duplicate payment')
    qty,debit,fee,ref=preview(D('101.059'),D(100),'Base','SPY',None)
    require(qty==ONE and debit==D('101.05') and fee==D('1.05') and ref==0,'SPY charge')
    require(preview(D(100),D(100),'Base','BTC',D(1))[-1]==1,'volume refusal')
    require(preview(D('9.999'),D(100),'Stress','BTC',D(1000))[1]==0,'minimum budget')
    c=Ledger('Keep','Base')
    c.buy('BTC',D(100),D(100),day,D(1000))
    rejects(lambda:c.transfer())
    rejects(lambda:c.sell('BTC',D(1),D(1000)))
    rejects(lambda:c.sell('BTC',D(100),D(1)))
    c.sell('BTC',D(100),D(1000))
    rejects(lambda:c.transfer())
    rejects(lambda:c.buy('SPY',D(100),D(100),day))
    c.settle()
    require(c.transfer()==0 and abs(BASE-c.cash-c.fees)<EPS,'flat price loss')
    dd=Fall(D(100),day)
    for v in (120,90,150,120):
        dd.step(D(v),day)
    require(dd.dd==D('.25') and dd.worst==30,'drawdown')
    print('Synthetic counterexamples passed.')

if __name__=='__main__':
    run()
