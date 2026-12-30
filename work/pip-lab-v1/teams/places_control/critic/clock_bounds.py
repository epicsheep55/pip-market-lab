"""Conservative ranges for the supplemental question in Clock.md."""
import json
from collections import Counter
from datetime import UTC, datetime
from replay import (HERE, SOURCE, SYMS, Q, sha, read_bars, records, sales, resolve,
                    check, rotate, net_return, save)


def bound(entry, low, high, k):
    return net_return(max(low/entry,Q(17,20)),k), net_return(high/entry,k)


def test():
    # The floor is protected only under the frozen exact-fill model.
    check(bound(Q(100),Q(75),Q(102),'standard')==(-101306,3672), 'Unordered stops')
    check(bound(Q(100),Q(99),Q(102),'stress')==(-24723,-6309), 'Surviving substitute')
    check(bound(Q(100),Q(85),Q(100),'stress')==(-110657,-18585), 'Exact touch')
    check(bound(Q(100),Q(100),Q(100),'standard')==(-8678,-8678), 'No intraday range')


def main():
    test()
    receipt=json.loads((HERE/'Check.json').read_text(encoding='utf-8'))
    check(all(sha(SOURCE/p)==digest for p,digest in receipt['sources'].items()),'Input drift')
    prices,highs={},{}
    for s in SYMS:
        path=SOURCE/'prices'/f'{s}.csv'
        prices[s]=read_bars(records(path))
        highs[s]={r['date']:Q(r['high']) for r in records(path)}
    ledger=sales(records(SOURCE/'Sales.csv'))
    rows,windows=[],[]
    for (w,c),lots in ledger.items():
        total=Counter()
        for k in range(1,12):
            count=Counter(dict(pairs=0,original_low=0,earlier=0,final_open=0,
                               unresolved=0,both_low=0,survived=0,chosen=0,base=0,
                               substitute_low=0,substitute_high=0))
            for a in lots:
                s=rotate(a.ticker,k)
                b=resolve(prices[s],a,c)
                low=high=b.net
                if a.reason=='stop':
                    count['original_low']+=1
                    if b.day<a.end:
                        count['earlier']+=1
                    elif b.reason=='gap':
                        count['final_open']+=1
                    else:
                        check(b.reason in ('stop','end') and b.day==a.end,'Invalid pair')
                        count['unresolved']+=1
                        count['both_low' if b.reason=='stop' else 'survived']+=1
                        low,high=bound(prices[s][a.start].opening, prices[s][a.end].low,
                                       highs[s][a.end.isoformat()],c)
                check(low<=b.net<=high,'Frozen result outside envelope')
                count.update(pairs=1,chosen=a.net,base=b.net,substitute_low=low,substitute_high=high)
            check(count['original_low']==count['earlier']+count['final_open']+count['unresolved'],
                  'Endpoint accounting')
            count.update(lead_floor=count['chosen']-count['substitute_high'],
                         lead_base=count['chosen']-count['base'],
                         lead_ceiling=count['chosen']-count['substitute_low'])
            total.update(count)
            rows.append(dict(window=w,cost=c,shift=k,**count))
        own=next(f for f in receipt['facts'] if (f['window'],f['cost'])==(w,c))
        check(total['lead_base']==own['lead_x11'] and total['both_low']==own['both_touched_same_day']
              and total['survived']==own['stop_to_close_count'],'Base totals failed')
        windows.append(dict(window=w,cost=c,**total))
    save(HERE/'Clock.csv',rows)
    result=dict(utc=datetime.now(UTC).isoformat(),synthetic_tests=4,
                local={p:sha(HERE/p) for p in ('Check.json','Clock.md','clock_bounds.py','Clock.csv')},
                units='All money totals sum eleven shifts in microdollars. Divide each by 11 for the mean.',
                windows=windows)
    (HERE/'Clock.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(windows,indent=2))


if __name__=='__main__':
    main()
