"""PIP-378b. Read-only verification. Each printed amount uses US dollars."""
from collections import Counter
from datetime import timedelta
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[1]/'ideas/round43'
PIN = '8d0ad37336e3dad80ca6a93e9b0de677ae20a9bc36eb1a67e2474c7fb27e0027'
PRIOR = '165e9f3e6c5df0a690fd029d1cb9b70f0dc1741a8da1e655bdb3fcc0a739188a'
SCOPE = 'e122fb14f9f394576cad7931b936095be1c9a1e7e66770afc5d6ac4c79595484'


def verify():
    if not __debug__:
        raise RuntimeError('assertions required')
    assert sha256((HERE/'Scope.md').read_bytes()).hexdigest()==SCOPE
    path = HERE.parent/'round43/settlement.py'
    assert sha256(path.read_bytes()).hexdigest()==PRIOR
    old = run_path(str(path))
    old['guard']()
    prior = json.loads(old['pinned'](ARCHIVE/'Agreement.json',PIN))
    def table(name):
        return list(old['read'](old['pinned'](ARCHIVE/name, prior['files'][name])))
    accounts,sales,reviews = map(table,('Accounts.csv','Sales.csv','Reviews.csv'))
    assert (len(accounts),len(sales),len(reviews))==(8,862,9744)
    def case(row):
        return tuple(row[k] for k in ('window','feed','micro'))
    cases = list(product(('full','restart'),('kucoin','binance'),('0','200')))
    assert set(map(case,accounts))==set(cases)==set(map(case,reviews))==set(map(case,sales))
    results,months,coins,full = [],[],[],{}
    for k in cases:
        w,feed,micro = k
        a, = (r for r in accounts if case(r)==k)
        rows = [r for r in sales if case(r)==k]
        slots = [r for r in reviews if case(r)==k]
        first = old['stamp'](old['DATES'][w])
        last = old['stamp'](old['END'])
        assert len(slots)==(last-first).days*4
        assert all(old['stamp'](r['decision'])==first+i*timedelta(hours=6) for i,r in enumerate(slots))
        identity = lambda r: (r['decision'],r['symbol'])
        assert [identity(r) for r in slots if r['status']=='bought']==[identity(r) for r in rows]
        old['reconcile'](('r43',*k),rows,a)
        totals = old['attribution'](w,rows)
        amounts = {label:t['net'] for label,t in totals.items()}
        best,gain = old['strongest'](amounts)
        cash = D(a['cash'])
        # Independent cash-flow check excludes each month by timestamp, not by a stored net.
        credits = [(old['stamp'](r['exit']).strftime('%Y-%m'),r['symbol'],F(r['credit'])-F(r['debit']))
                   for r in rows]
        assert F(cash)==8+sum(v for _,_,v in credits)
        remaining = {label:8+sum(v for t,_,v in credits if t!=label) for label in totals}
        low = min([F(cash),*remaining.values()])
        assert low==F(cash-gain)
        assert best==(min(t for t,v in remaining.items() if v==low) if low<F(cash) else '')
        group = dict(window=w,feed=feed,micro=micro)
        allocation = Counter()
        for r in rows:
            allocation[r['symbol']] += D(r['net'])
        top,largest = old['strongest'](allocation)
        assert (top,cash-largest,cash-allocation['ZEC'])==(a['top'],D(a['no_asset']),D(a['no_zec']))
        for symbol in ('BNB','BTC','ETH','SOL','TAO','XRP','ZEC'):
            trades = [r for r in rows if r['symbol']==symbol]
            assert 8+sum(v for _,s,v in credits if s!=symbol)==F(cash-allocation[symbol])
            coins.append(dict(**group,symbol=symbol,sales=len(trades),net=allocation[symbol],
                              cash_without=cash-allocation[symbol]))
        for label,t in totals.items():
            assert F(t['net'])==F(cash)-remaining[label]
            months.append(dict(**group,month=label,sales=t['n'],net=t['net'],cash_without=cash-t['net']))
        leaders = Counter()
        for r in rows:
            if r['exit'][:7]==best:
                leaders[r['symbol']] += D(r['net'])
        winner,value = old['strongest'](leaders)
        if w=='full':
            full[feed,micro]=[{kk:vv for kk,vv in r.items() if kk not in ('window','settled')} for r in rows
                              if r['decision']>=old['DATES']['restart']]
        repeated = sum({kk:vv for kk,vv in r.items() if kk not in ('window','settled')} in full[feed,micro]
                       for r in rows) if w=='restart' else ''
        results.append(dict(**group,sales=len(rows),months=len(totals),positive=sum(n>0 for n in amounts.values()),
                            zero=sum(n==0 for n in amounts.values()),empty=sum(t['n']==0 for t in totals.values()),
                            cash=cash,best_month=best,removed=gain,cash_without_month=cash-gain,
                            above_cash=int(cash>8),survives=int(cash-gain>8),month_top=winner,month_top_net=value,
                            btc=allocation['BTC'],zec=allocation['ZEC'],other=cash-8-allocation['BTC']-allocation['ZEC'],
                            top=top,top_net=largest,cash_without_top=cash-largest,cash_without_zec=cash-allocation['ZEC'],
                            repeated_restart=repeated))
    assert len(months)==80 and len(coins)==56 and sum(r['sales'] for r in months)==862
    return {'Accounts.csv':old['table'](results),'Months.csv':old['table'](months),'Coins.csv':old['table'](coins)}


if __name__=='__main__':
    assert len(sys.argv)==1
    observed = verify()
    for name,raw in observed.items():
        assert raw==(HERE/name).read_bytes(), name
        print(name,sha256(raw).hexdigest())
    print(observed['Accounts.csv'].decode('ascii'),end='')

