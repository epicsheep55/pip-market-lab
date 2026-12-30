"""Freeze the independent method after arithmetic and missing-data controls."""
import sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from basis import *
from sessions import tests

def artificial():
    # Three shares at $1,000 from the 10% sleeve. A $3 distribution on the
    # purchase day is excluded. A same-day split and payout from $500 units
    # then produces six shares and a $12 gross entitlement. A second $24 claim
    # goes unpaid. Final $600 benchmark multiplied by six less charges.
    a,b,c=date(2021,1,29),date(2021,2,26),date(2021,3,31)
    obs={}
    for day,price,split,dividend,due in [(a,1000,4,3,a),(b,500,2,2,date(2021,2,27)),(c,600,1,4,None)]:
        obs[day]={sym:Row(day,sym,(price if sym=='NVDA' else 100000)*BASE,split,dividend*BASE,due)for sym in SYMBOLS}
    def run(ds):
        return window(obs,ds,{a,b,c},40000,'mix',5,'test')
    r=run([a,b,c])
    check([r[k]for k in ('spy','nvda','googl')]==[0,3,0],'unit budget')
    check([r[k]for k in ('initial_cash','paid','unpaid','sale','proceeds','end_value','net','drawdown')]==
          ['36997.5','12','24','3597.2','40606.7','40630.7','630.7','5'],'split, payout and costs')
    check(r['hits']==0 and r['loss_months']==0 and r['worst_month']=='7','first month')
    r=run([a,b])
    check((r['paid'],r['unpaid'],r['end_value'],r['proceeds'])==('0','12','40007','39995'),'weekend receivable')
    r=run([b,c])
    check((r['nvda'],r['paid'],r['unpaid'])==(7,'0','28'),'new split-day buyer')
    r=window(obs,[a,b,c],{a,b},40000,'mix',5,'test')
    check(r['worst_month']=='7' and r['net']=='630.7','partial close')
    r=window(obs,[a,b,c],{a,b,c},8,'index',20,'test')
    check((r['net'],r['sale'],r['initial_cash'],r['paid'],r['unpaid'])==('0','0','8','0','0'),'idle cash')
    for bp in (5,20):
        debit=leg(numeric('1'),bp,True)*7+BASE
        check(entry(debit,BASE,bp)==(7,debit),'exact budget')
        check(entry(debit-1,BASE,bp)[0]==6,'budget minus one unit')
        check(entry(BASE,BASE,bp)==(0,0),'cannot pay for one share')
        check(closeout(0,BASE,bp)==0,'no fee without sale')
        check(closeout(7,BASE,bp)+debit==14*BASE,'symmetric charge')
    return 17

def corrupt():
    raw=b'day,symbol,close,split,dividend,pay\n'+b''.join(f"2014-01-02,{s},1,1,0,\n".encode()for s in SYMBOLS)
    q=parse(raw,False)
    check(len(q)==1 and len(next(iter(q.values())))==3,'valid width')
    changes=[raw.replace(b'SPY',k) for k in (b'GOOG',b'GOOGL',b'')]
    changes.extend(raw.replace(b',1,1,0,',k) for k in (b',NaN,1,0,',b',-1,1,0,',b',1,0,0,',
                       b',1,1,-1,',b',1,1,0,2014-01-03',b',1,1,1,2013-12-31',b',0,1,0,'))
    changes+=[raw+b'2014-01-02,SPY,1,1,0,\n', raw.replace(b'2014-01-02,GOOGL',b'2013-12-30,GOOGL'),
              raw.replace(b'2014-01-02,GOOGL,1,1,0,\n',b''),raw.replace(b'close',b'adjclose')]
    for item in changes:
        try:parse(item,False)
        except ValueError:continue
        raise AssertionError('bad tape accepted')
    try:parse(raw)
    except ValueError:return len(changes)+1
    raise AssertionError('partial calendar')

def main():
    tests()
    cases=artificial()
    bad=corrupt()
    pins={k:stamp((HERE/k).read_bytes())for k in ('../Plan.md','Design.md','sessions.py','SessionProof.json','challenge.py','basis.py')}
    o={"pins":pins,"synthetic_accounts":2128,"arithmetic_checks":cases,"rejected_bad_tapes":bad,
       "rejected_bad_calendars":6,"read_any_actual_market_data":False,"eligible_for_execution":False}
    print(write_or_check('Method.json',encode(o)),cases,bad)
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'runtime')
    main()
