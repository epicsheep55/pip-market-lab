"""PIP-183. Rebuild the six public ledgers and original conversion arithmetic offline."""
import csv
import gzip
import hashlib
import json
import re
import sys
from datetime import date, timedelta
from fractions import Fraction
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PREVIEW = sys.argv[1] if len(sys.argv) > 1 else 'Lab-893d5b5a5415.html'
if not re.fullmatch(r'Lab-[a-f0-9]{12}\.html', PREVIEW):
    raise ValueError('expected a versioned lab preview')
SOURCES = {}
CASH = 8_000_000
METHODS = {'three_places':['Keep','Hold'], 'teams/creative_patience':['Once','Wait'],
           'teams/relative_cash':['Absolute','Relative']}


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def source(name):
    data = (LAB / name).read_bytes()
    SOURCES[name] = hashlib.sha256(data).hexdigest()
    if name.endswith('.gz'):
        data = gzip.decompress(data)
    if '.csv' in name:
        return list(csv.DictReader(data.decode('utf-8-sig').splitlines()))
    if name.endswith('.json'):
        return json.loads(data)
    return data.decode('utf-8')


def matches(row, options):
    return not row.get('excluded') and row.get('basket','BNB+BTC+ETH') == 'BNB+BTC+ETH' and row['mode'] in options


def rebuild():
    records = {}
    for folder, modes in METHODS.items():
        patience = folder.endswith('patience')
        account = source(folder + ('/Accounts.csv' if patience else '/Accounts.json'))
        sales = source(folder + '/Sales.csv')
        marks = source(folder + '/Daily.csv')
        denials = source(folder + ('/Denied.csv' if patience else '/Declined.csv'))
        for r in account:
            if not matches(r, modes):
                continue
            window, cost, mode = (r[k] for k in ('window','cost','mode'))
            key = window+'-'+cost
            def relevant(x):
                return matches(x, modes) and all(x[k]==r[k] for k in ('window','cost','mode'))
            ledger = list(filter(relevant, sales))
            daily = list(filter(relevant, marks))
            first = date(2020 if window=='early' else 2024,1,1)
            check(len(daily)==(1461 if window=='early' else 1065),key+' daily length')
            peak, decline = CASH, Fraction()
            for i, row in enumerate(daily):
                check(row['date']==str(first+timedelta(days=i)),key+' chronology')
                value = int(row['equity'])
                peak = max(peak, value)
                decline = max(decline, Fraction(peak-value,peak))
            changes = [int(s['credit']) - int(s['stake']) - int(s['fixed']) for s in ledger]
            check(changes==[int(s['net']) for s in ledger],key+' net sale')
            total, gross = sum(changes), sum(int(s['gross']) for s in ledger)
            best = max(0,*changes)
            metrics = dict(final=CASH+total, net=total, gross=gross, sales=len(ledger),
                           fees=gross-total, wins=sum(n>0 for n in changes), rejected=sum(map(relevant, denials)),
                           drawdown=round(float(100*decline),9), without_best=total-best)
            for field, value in metrics.items():
                src = {'drawdown':'drawdown_pct', 'fees':'costs' if patience else 'fees'}.get(field,field)
                check(float(r[src])==value,key+' '+mode+' field '+src)
            check(int(daily[-1]['cash'])==metrics['final']==int(daily[-1]['equity']),key+' closed')
            records.setdefault(key,{})[mode]=metrics
    check(len(records)==4 and all(len(x)==6 for x in records.values()), 'four scenarios by six modes')
    return records


def conversions():
    base='teams/reverse_costs/'
    summary=source(base+'Replay.json')['intervals']
    treatments=['post_buy','unchanged']
    curves={v:[] for v in treatments}
    reference={}
    for sample, clock in [('opening','00:10'),('late','23:20')]:
        grid=source(base+'Grid-'+sample+'.csv.gz')
        funding=summary[sample]['funding']
        fee=(50_000*funding['mark_micro']+10**9-1)//10**9
        rounded=589_000+2*((fee+99)//100)*100
        check(rounded==599600 and fee==funding['network_leg'],sample+' costs')
        reference[sample]=dict(per_leg=fee, before_exact=589000+2*fee, before_rounded=rounded)
        for t in treatments:
            for rank in [1,2,3]:
                selected=[r for r in grid if r['reserves']==t and int(r['rank'])==rank]
                selected.sort(key=lambda r:int(r['cut_bps']))
                check([int(r['cut_bps']) for r in selected]==list(range(10000)),sample+' grid size')
                returns=[]
                for r in selected[:76]:
                    check(r['state']=='priced', sample+' model status')
                    net=int(r['before_network_micro'])-2*fee
                    check(net==int(r['after_network_micro']),sample+' fees')
                    returns.append(net)
                curves[t].append(dict(clock=clock,rank=rank,fee=2*fee,returns=returns))
    for t, series in curves.items():
        net_counts=[sum(r['returns'][i]>=589000 for r in series) for i in range(76)]
        old_counts=[sum(r['returns'][i]+r['fee']>=599600 for r in series) for i in range(76)]
        reference[t]=dict(exact_all=[i for i,v in enumerate(net_counts) if v==6],
                          rounded_all=[i for i,v in enumerate(old_counts) if v==6],
                          boundary={str(i):dict(exact=net_counts[i],rounded=old_counts[i],
                              weakest_net=min(r['returns'][i] for r in series),
                              weakest_before=min(r['returns'][i]+r['fee'] for r in series))
                              for i in (0,46,47,48,49,75)})
    check(set.intersection(*(set(reference[t]['exact_all']) for t in treatments))==set(range(49)),'48 threshold')
    check(set.intersection(*(set(reference[t]['rounded_all']) for t in treatments))==set(range(47)),'46 threshold')
    return curves,reference


if __name__=='__main__':
    accounts=rebuild()
    curves,thresholds=conversions()
    text=source('decision_lab/'+PREVIEW)
    embedded=next(line for line in text.splitlines() if line.startswith('const D='))[8:].rstrip(';')
    shown=json.loads(embedded)
    check(shown['long']==accounts,'embedded long strategy values')
    check(shown['conversions']==curves,'embedded conversion values')
    check(SOURCES['decision_lab/'+PREVIEW].startswith(PREVIEW[4:16]),'short hash')
    receipt=dict(sources=SOURCES,long=accounts,conversions=curves,thresholds=thresholds,
                 script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    data=(json.dumps(receipt,sort_keys=True,indent=2)+'\n').encode('ascii')
    dest=HERE / PREVIEW.replace('.html','-Arithmetic.json')
    if not dest.exists():
        with dest.open('xb') as f:
            f.write(data)
    check(dest.read_bytes()==data,'receipt changed')
    print('24 full and without-best calculations, 912 immediate returns and 2 thresholds matched.')
