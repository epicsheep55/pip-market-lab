"""Secondary cross-check of the optional lead readout using the independently matched ledgers."""
from collections import Counter
import csv
from datetime import UTC,datetime
import json
from audit import RESULTS, save
from reconstruct import HERE,GROUPS,ensure
from preflight import digest

def standard(name,group):
    with (RESULTS/(name+'.csv')).open(encoding='ascii',newline='') as fp:
        return [r for r in csv.DictReader(fp) if r['group']==group and r['scenario']=='standard' and
                r['rule']=='renew' and not r['omitted']]

def date(t):
    return datetime.fromtimestamp(int(t),UTC).isoformat()

def interval(r):
    return tuple(r[k] for k in ('symbol','entry','exit','stake','net','ratio','reason','extensions'))

def details(r):
    return dict(entry=date(r['entry']),exit=date(r['exit']),symbol=r['symbol'],stake=int(r['stake']),
                net=int(r['net']),hours=int(r['duration']),renewals=int(r['extensions']),
                first_expiry_net=int(r['original_net']) if r['original_net'] else None,
                extension_delta=int(r['extension_delta']) if r['extension_delta'] else None)

def top(rows,opening):
    value,share,stamp=('peak_open_value','peak_open_share','peak_open_time') if opening else (
                         'sale_value','sale_share','exit')
    r=max(rows,key=lambda ev:float(ev[share]))
    return dict(idle_cash=int(r['idle_cash']),share=float(r[share]),stake=int(r['stake']),
                symbol=r['symbol'],utc=date(r[stamp]),value=int(r[value]))

def report(group):
    rows=standard('trades',group)
    main=[r for r in rows if r['window']=='full']
    resets=[r for r in rows if r['window']!='full']
    common={interval(r) for r in main} & {interval(r) for r in resets}
    broad={interval(r) for r in rows}
    ensure(len(broad)==len(main)+len(resets)-len(common),'event identity')
    best=max(main,key=lambda r:int(r['net']))
    continued=[r for r in main if int(r['extensions'])>0]
    deltas=[int(r['extension_delta']) for r in continued]
    carry=Counter()
    net=Counter()
    for r in main:
        net[r['symbol']]+=int(r['net'])
        if r['extension_delta']:
            carry[r['symbol']]+=int(r['extension_delta'])
    exposure=[r for r in standard('exposure',group) if r['window']=='full']
    renewal=[r for r in standard('renewals',group) if r['window']=='full']
    return dict(sales=len(main),reset_sales=len(resets),same_sales=len(common),
                only_full=len(main)-len(common),only_resets=len(resets)-len(common),
                priced_events_union=len(broad),most_profitable_closed_sale=details(best),
                most_profitable_repeated=interval(best) in common,
                largest_extension_difference=details(continued[deltas.index(max(deltas))]),
                smallest_extension_difference=details(continued[deltas.index(min(deltas))]),
                extension_zero=deltas.count(0),extension_positive=sum(x>0 for x in deltas),
                extension_negative=sum(x<0 for x in deltas),closed_net_by_symbol=dict(net),
                first_expiry_difference_by_symbol_on_closed_sales=dict(carry),
                first_expiry_difference_closed=sum(deltas),peak_open_share=top(exposure,True),
                sale_share=top(exposure,False),counts_by_symbol=dict(Counter(r['symbol'] for r in main)),
                renewals_by_disposition=dict(Counter(r['disposition'] for r in renewal)),
                unresolved={r['window']:bool(r['unpriced_at']) for r in standard('cases',group)})

def main():
    lead=HERE.parent
    ensure(digest(HERE/'receipt.json')=='f5feea7e2e5768d3fdd8dc44c61fb9aee40651bf93f767d6024de7cf51f514f3',
           'matched receipt')
    locked=json.loads((HERE/'receipt.json').read_bytes())['details']
    for path,sha in locked['ledgers'].items():
        ensure(digest(RESULTS/path)==sha,'verified ledger changed')
    ensure(digest(lead/'readout.json')=='8be6b822fea8159ffb2924c16a8f2219fc71ebb7f5a94c3ecdb291a78bf424e0',
           'readout identity')
    readout=json.loads((lead/'readout.json').read_bytes())['sealed']
    with (RESULTS/'cases.csv').open(newline='',encoding='ascii') as fp:
        ensure(all(not r['unpriced_at'] for r in csv.DictReader(fp)),'interruption')
    results={g:report(g) for g in GROUPS}
    expected=dict(code=digest(lead/'readout.py'),source=locked['lead'],interruptions=[],standard=results)
    ensure(expected==readout,'readout differs from matched ledgers')
    print(save('summary.json',dict(matched=True,verified=digest(HERE/'receipt.json'),
               readout=digest(lead/'readout.json'),driver=digest(HERE/'summaries.py'),
               repeated_sales={g:s['same_sales'] for g,s in results.items()})))

if __name__=='__main__':
    main()
