"""Can an adverse move on precommitted units explain the entire missed amount?"""
from collections import defaultdict
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from journal import D, ONE, ZERO, GOAL, EPS, HERE, LEAD, hash_file, export, history, read_csv, cents, near, require


def sources():
    return {f:hash_file(HERE/f) for f in ('Seal.json','Attribution.md','pricing.py')}


def selector(row):
    return tuple(row[k] for k in ('strategy','cost','policy','scenario','start'))


def amount(value):
    return str(value.quantize(D('0.01')))


def diagnose():
    require(sources()==json.loads((HERE/'PricingSeal.json').read_text()),'timing supplement change')
    inputs = {k: LEAD/'results'/k for k in ('Months.csv','Orders.csv')}
    check = json.loads((HERE/'Receipt.json').read_bytes())
    require({k:hash_file(v) for k,v in inputs.items()}==check['inputs'],'journal source')
    calendar, marks, _ = history()
    orders = defaultdict(list)
    rows = defaultdict(list)
    for o in read_csv(inputs['Orders.csv']):
        if o['scenario']=='normal':
            orders[selector(o),o['filled'][:7]].append(o)
    for m in read_csv(inputs['Months.csv']):
        if m['scenario']=='normal':
            rows[selector(m)].append(m)
    results = []
    for key,case in sorted(rows.items()):
        r = D('.002') if key[1]=='stress' else D('.0005')
        qualified, losses, all_misses, initial = 0, [], [], None
        free = D(40000)
        protected = ZERO
        for m in case:
            month = m['month']
            trades = orders[key,month]
            paid = D(m['paid'])
            if int(m['active']) and paid<GOAL:
                all_misses.append(GOAL-paid)
            if trades and D(m['request'])==GOAL and D(m['prepay_net'])>=84000 and +                    D(m['protected'])==protected and all(o['side']=='sell' for o in trades):
                before = free
                filled = free
                for o in trades:
                    require(o['filled']==calendar[month][0] and o['settled']==calendar[month][3],
                            'normal trading clock')
                    sym = o['ticker']
                    q = D(o['units'])
                    before += q*marks[o['planned']][sym]*(ONE-r)-ONE
                    filled += q*marks[o['filled']][sym]*(ONE-r)-ONE
                near(filled,m['prepay_cash'],'cash from first close')
                if abs(before-GOAL) < EPS:
                    near(cents(before),GOAL,'coverage at previous close')
                    qualified += 1
                    correct = min(GOAL,cents(filled))
                    require(correct==paid,'signed gap and actual miss')
                    if paid<GOAL:
                        require(filled<before,'no adverse change')
                        losses.append(GOAL-paid)
                        if initial is None:
                            initial=(m['bill_date'],amount(before),amount(filled),amount(paid))
            free = D(m['free'])
            protected = D(m['protected'])
        require(sum(losses,ZERO)<=sum(all_misses,ZERO),'attribution exceeds total')
        first, expected, actual, received = initial or ('','','','')
        results.append(dict(**{k:case[0][k] for k in ('strategy','cost','policy','scenario','start')},
                qualifying=qualified,all_missed=len(all_misses),all_unmet=amount(sum(all_misses,ZERO)),
                pricing_missed=len(losses),pricing_unmet=amount(sum(losses,ZERO)),
                other_missed=len(all_misses)-len(losses),
                other_unmet=amount(sum(all_misses,ZERO)-sum(losses,ZERO)),
                pricing_worst=amount(max(losses,default=ZERO)),first_miss=first,
                first_expected=expected,first_actual=actual,first_received=received))
    require(len(results)==120,'normal paths')
    print(export('Pricing.csv',results))


if __name__=='__main__':
    require(sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and
            sys.dont_write_bytecode,'Python 3.12 -B -I -S')
    if sys.argv[1:]==['seal']:
        print(export('PricingSeal.json',sources()))
    elif sys.argv[1:]==['verify']:
        diagnose()
    else:
        raise SystemExit('seal or verify')
