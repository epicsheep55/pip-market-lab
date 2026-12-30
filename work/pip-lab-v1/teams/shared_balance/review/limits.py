"""Post-score diagnostics only. Reconcile late fees, interruption identity and sample counts."""
from collections import Counter
import csv
from datetime import UTC,datetime
import json
from observations import HERE,RULES,PRIORITY,require,sha,size
from lock import record

RESULTS=HERE.parent/'results'

def ledger(label):
    path=RESULTS/(label+'.csv')
    expected=json.loads((RESULTS/'receipt.json').read_bytes())['sealed']['files'][path.name]
    require(sha(path)==expected['sha256'],'published ledger changed')
    with path.open(encoding='ascii',newline='') as f:
        yield from csv.DictReader(f)

def stamp(t):
    return datetime.fromtimestamp(int(t),UTC).isoformat()

def main():
    original=sha(HERE/'receipt.json')
    lead=sha(RESULTS/'receipt.json')
    require(original=='a9f77b38ba66f0025479260e977fc2091f75546bd804a6b37bdddce6b7400736','review outcome')
    require(lead==json.loads((HERE/'receipt.json').read_bytes())['details']['lead'],'lead mismatch')
    chosen=lambda r:r['window']=='full' and r['plan']=='three'
    cases={r['scenario']:r for r in ledger('cases') if chosen(r)}
    sales={r['scenario']:r for r in ledger('trades') if chosen(r)}
    sleeves={r['group']:int(r['sales']) for r in ledger('sleeves') if chosen(r) and r['scenario']=='standard'}
    require(set(sleeves)==set(PRIORITY) and sum(sleeves.values())==int(cases['standard']['sales']),
            'category sales')
    post=Counter()
    for order in ledger('admissions'):
        if not chosen(order): continue
        case=order['scenario']
        if int(order['decision'])>int(sales[case]['exit']):
            require(order['reason']=='too_small' and order['available']==cases[case]['cash'],
                    'unexpected admission after last sale')
            post[case]+=1
    boundaries={}
    for scenario,r in cases.items():
        final=int(r['terminal_cash'])
        fee=RULES[scenario][1]
        minimum=(420000+2*fee)*10
        require(size(minimum,fee)==420000 and not size(minimum-1,fee),'cash threshold')
        require((final<minimum)==(size(final,fee)==0),'terminal capacity')
        require((not post[scenario]) or final<minimum,'late admissions')
        boundaries[scenario]=dict(last_sale_utc=stamp(sales[scenario]['exit']),cash=final,
                                  required_cash=minimum,amount_above_floor=final-minimum,
                                  affordable_ticket=size(final,fee),later_small_signals=post[scenario])
    holes=Counter((r['window'],r['plan'],r['reference'],r['missing'],stamp(r['unpriced_at']))
                  for r in ledger('passive') if not r['net'])
    return dict(analysis='post-score diagnostic',driver=sha(HERE/'limits.py'),review=original,
                lead=lead,sales_by_group=sleeves,boundaries=boundaries,
                unknown_passive=[dict(window=w,plan=p,reference=r,symbol=s,first_gap=t,cases=count)
                                 for (w,p,r,s,t),count in sorted(holes.items())])

if __name__=='__main__':
    print(record('limits.json',main(),True))
