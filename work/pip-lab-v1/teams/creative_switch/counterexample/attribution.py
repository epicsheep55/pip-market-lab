"""Retrospective decomposition of common-date and one-policy-only sales at standard costs."""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from datetime import date
from collections import Counter
import json
from hashlib import sha256
from support import read, require, publish, PLAN, CONFIG, LEAD, HERE, LAB, CASES, BUY, decompose
from ceiling import source, dates, monday, STYLES, DAY, DESIGN, SCOPE

CEILING = '8a87186f67f522685262e677337bab71505d3524171df84393474afd5d37d902'
POLICIES = ('cautious','prior','momentum','matched_prior','matched_momentum')

def previous(t,shadow):
    require(t.weekday()==0)
    scores = []
    for j in range(3):
        paid = [shadow(d,j)[1] for d in dates(t-7*DAY,t)]
        if None in paid:
            return 'gap'
        scores.append(sum(paid))
    return STYLES[scores.index(max(scores))]

def comparison(data, start, end, w):
    select,_,shadow = data
    dates_in_window = list(dates(start,end))
    weeks = sorted({monday(d) for d in dates_in_window})
    choice = {t:select(t) for t in weeks}
    prior = {t:previous(t,shadow) for t in weeks}
    require(w['admits']=={t.isoformat():v for t,v in choice.items() if v in STYLES})
    accounts, summary = {}, {}
    for key in POLICIES:
        purchases, seen, cash, unresolved = {},Counter(),8_000_000,None
        for d in dates_in_window:
            t = monday(d)
            if unresolved:
                seen['after_gap'] += 1
                continue
            if key.startswith('matched_') and choice[t] not in STYLES:
                seen['week_closed'] += 1
                continue
            name = key.removeprefix('matched_')
            selected = {'cautious':choice[t], 'prior':prior[t], 'momentum':'momentum'}[name]
            if selected not in STYLES:
                seen['week_closed'] += 1
                continue
            symbol, net = shadow(d,STYLES.index(selected))
            if symbol is None:
                seen['raw_skip_or_missing_entry'] += 1
                continue
            if (d-DAY) in purchases and purchases[d-DAY][0]==symbol:
                seen['held_yesterday'] += 1
                continue
            if BUY + 2*CASES['standard'][1] > min(cash//10,820_000):
                seen['insufficient'] += 1
                continue
            purchases[d] = (symbol,net)
            if net is None:
                unresolved = d.isoformat()
                seen['unpriced'] += 1
            else:
                seen['sold'] += 1
                cash += net
        require(sum(seen.values())==len(dates_in_window))
        require(len(purchases)==seen['sold']+seen['unpriced'])
        closed_net = sum(v for s,v in purchases.values() if v is not None)
        require(cash==8_000_000+closed_net)
        accounts[key] = purchases
        summary[key] = dict(closed_net=closed_net,net=closed_net if not unresolved else None,
                            unresolved=unresolved,categories=dict(seen),
                            entries={d.isoformat():p for d,p in purchases.items()})
    comparisons = {}
    for key in POLICIES[1:]:
        partial = decompose(accounts['cautious'],accounts[key])
        if summary[key]['net'] is not None and summary['cautious']['net'] is not None:
            diff = summary['cautious']['net'] - summary[key]['net']
            require(partial['closed_subtotal_difference']==diff)
            partial['net_difference'] = diff
        else:
            partial['net_difference'] = None
        comparisons[key] = partial
    return dict(ledger=summary,difference=comparisons)

def main():
    sealed = json.loads(read(HERE/'Ceiling.json',CEILING))
    read(HERE/'ceiling.py',sealed['method'])
    read(HERE/'support.py',sealed['support'])
    read(HERE/'Plan.md',PLAN)
    read(HERE/'Calendar.md',SCOPE)
    read(LEAD/'Plan.md',DESIGN)
    cfg = json.loads(read(LAB/'protocol.json',CONFIG))['data']
    result = dict(ceiling=CEILING,method=sha256(read(Path(__file__).resolve())).hexdigest(),
                  units='microdollars',scenario='standard',periods={})
    for group in ('majors','solana'):
        data = source(group,cfg)
        months = cfg['periods'][group]
        for i,name in ((1,'validation'),(2,'later')):
            key = group+'_'+name
            a = date.fromisoformat(months[i]+'-01')
            b = date.fromisoformat(months[i+1]+'-01')
            result['periods'][key]=comparison(data,a,b,sealed['periods'][key])
    return result

if __name__=='__main__':
    out = main()
    print(publish('Attribution.json',out))
    for k,obj in out['periods'].items():
        print(k,[(name,v['net'],v['unresolved']) for name,v in obj['ledger'].items()])
        for name,d in obj['difference'].items():
            print(name,d)
