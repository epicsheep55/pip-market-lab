"""Summaries from frozen accounts and settlements only. No market loading."""
from decimal import Decimal as D
from itertools import product
from pathlib import Path
import csv
import io
import runpy
import sys

HERE=Path(__file__).resolve().parent
check=runpy.run_path(str(HERE/'check.py'))
sha,load,read,save,grouped,key,SOURCE=[check[f] for f in ('sha','load','read','save','grouped','key','SOURCE')]
PIN='c8e21b3714da34eccfcc7e5788d2e81622e9d60bfa4c807c17596834bdff6dba'


def report(name,rows,create):
    raw=io.StringIO(newline='')
    out=csv.DictWriter(raw,fieldnames=list(rows[0]),lineterminator='\n')
    out.writeheader()
    for row in rows:
        out.writerow({k:format(v,'f') if isinstance(v,D) else v for k,v in row.items()})
    print(name,save(name,raw.getvalue().encode('utf-8'),create))


def compare(create=False):
    assert sha(HERE/'Agreement.json')==PIN
    agreement=load(HERE/'Agreement.json')
    check['freeze']()
    for name,pin in agreement['files'].items():
        assert sha(HERE/name)==pin
    new,old=(grouped(folder,'Accounts') for folder in (HERE,SOURCE))
    sales=grouped(HERE,'Sales')
    dates=grouped(HERE,'Reviews')
    origins=grouped(HERE/'critic','Origins')
    summaries,spreads=[],[]
    for case in check['CASES']:
        window,feed,fee=case
        base=old[case]['']
        final=new[case]['']
        orig=D(base['cash'])
        cash=D(final['cash'])
        change=cash-orig
        saved=D(base['cost'])-D(final['cost'])
        gross=D(final['gross'])-D(base['gross'])
        data=agreement['comparisons']['|'.join(case)]
        assert D(data['delta'])==change==gross+saved
        assert sales[case].keys()==origins[case].keys()
        for t,lot in sales[case].items():
            record=origins[case][t]
            assert record['symbol']==lot['symbol'] and D(record['units'])==D(lot['units'])
            assert D(record['cap'])==D(lot['cap'])
            assert dates[case][t]['used']!='computed'
        summaries.append(dict(window=window,feed=feed,micro=fee,
                              days=487 if window=='full' else 122,
                              hours=11688 if window=='full' else 2928,
                              decisions=len(dates[case]),
                              matched=sum(bool(r['symbol']) for r in dates[case].values()),
                              joint_receipts=0, daily_sales=base['sales'], sales=final['sales'],
                              daily=orig,cash=cash,delta=change,passive=final['passive'],
                              daily_cost=base['cost'],cost=final['cost'],cost_saved=saved,
                              gross_change=gross,no_best=final['no_best'],top=final['top'],
                              no_asset=final['no_asset'],common=data['common_daily_lots'],
                              excluded=data['outside_signal'],displaced=data['removed']-data['outside_signal'],
                              added=data['added']))
    for window,fee in product(('full','restart'),('0','200')):
        a,b=((window,feed,fee) for feed in ('kucoin','binance'))
        original=abs(D(old[a]['']['cash'])-D(old[b]['']['cash']))
        after=abs(D(new[a]['']['cash'])-D(new[b]['']['cash']))
        left,right=dates[a],dates[b]
        assert left.keys()==right.keys() and all(left[t]['symbol']==right[t]['symbol'] for t in left)
        unlike=[t for t in left if left[t]['status']!=right[t]['status']]
        common=sales[a].keys() & sales[b].keys()
        assert all(sales[a][t]['symbol']==sales[b][t]['symbol'] for t in common)
        units=sum(D(sales[a][t]['units'])==D(sales[b][t]['units']) for t in common)
        exits=sum(sales[a][t]['exit']==sales[b][t]['exit'] for t in common)
        spreads.append(dict(window=window,micro=fee,daily_gap=original,consensus_gap=after,
                            gap_change=after-original,shared_buys=len(common),
                            purchase_union=len(sales[a].keys() | sales[b].keys()),
                            same_units=units,same_exit_hour=exits,
                            different_status=len(unlike),first_difference=min(unlike,default='')))
    report('Summary.csv',summaries,create)
    report('FeedGap.csv',spreads,create)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    compare(bool(sys.argv[1:]))
