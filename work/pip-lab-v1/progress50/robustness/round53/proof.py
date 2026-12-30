"""PIP-407. Minimum shared deletions of settled, fixed PIP-388 gains."""
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import time

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / 'ideas/round47'
PRIOR = HERE.parent / 'round51'
CELLS = ('kucoin|0','kucoin|200','binance|0','binance|200')
SCALE = 10**12
CASH = 8*SCALE
LIMIT = 100_000


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def table(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def exact(value):
    x = Decimal(value)*SCALE
    assert x == int(x)
    return int(x)


def money(n):
    return format(Decimal(n)/SCALE,'.12f')


def load():
    assert digest(HERE/'Scope.md')=='ba99f24e42c2d802111adfedc3d51be8f9e85d198a93090412a81010d8fbce4f'
    assert digest(PRIOR/'Seal.json')=='6644f67033bc75f6f535644b839bc27f29302295c95224484d73ae9a043ab504'
    seal=json.loads((PRIOR/'Seal.json').read_bytes())
    for f in ('Scope.md','Review.md','Histories.csv','Joint.csv'):
        assert digest(PRIOR/f)==seal[f]
    assert digest(SOURCE/'Release.json')=='c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c'
    release=json.loads((SOURCE/'Release.json').read_bytes())
    assert release['passed'] is False and release['accepted_for_live_use'] is False
    for name in ('Sales.csv','Accounts.csv','Agreement.json'):
        assert digest(SOURCE/name)==release['files'][name]
    assert digest(SOURCE/'Sales.csv')=='6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7'
    def by_cell(path):
        return {r['feed']+'|'+r['micro']:r for r in table(path) if r['window']=='full'}
    prior=by_cell(PRIOR/'Histories.csv')
    acct=by_cell(SOURCE/'Accounts.csv')
    bounds={r['scope']:r for r in table(PRIOR/'Joint.csv') if r['window']=='full' and r['micro']=='all'}
    rows={k:[] for k in CELLS}
    for r in table(SOURCE/'Sales.csv'):
        if r['window']=='full':
            cell=r['feed']+'|'+r['micro']
            amount=exact(r['credit'])-exact(r['debit'])
            assert amount==exact(r['net']) and r['entry'].endswith('Z')
            assert '2025-08-01'<=r['entry']<r['exit']<'2026-12-01'
            rows[cell].append((r['entry'][:10],amount,exact(r['settled'])))
    assert sum(map(len,rows.values()))==582
    for k,events in rows.items():
        a=acct[k]
        assert len(events)==int(a['sales'])==int(prior[k]['n'])
        assert not a['problem'] and all(exact(a[f])==0 for f in ('missing','unresolved','outstanding_debit'))
        cash=CASH
        for _,v,balance in events:
            cash+=v
            assert cash==balance
        assert cash==exact(a['cash'])==exact(prior[k]['cash'])>CASH
    return rows,bounds


def vectors(rows,mode):
    dates={}
    for k,lots in rows.items():
        d=dates[k]={}
        for t,v,_ in lots:
            d[t]=d.get(t,0)+v
    assert mode in ('common','union')
    op=set.intersection if mode=='common' else set.union
    labels=op(*(set(d) for d in dates.values()))
    return {t:tuple(d.get(t,0) for d in dates.values()) for t in sorted(labels)}


def solve(vectors, gains, maximum=7, cap=LIMIT, deadline=None):
    """Suffix bounds allow different best future dates for each ledger, so overestimate feasibility."""
    labels=sorted(vectors,key=lambda d:(-vectors[d][0],d))
    n,dim=len(labels),len(gains)
    best=[[(0,)*dim for _ in range(maximum+1)] for _ in range(n+1)]
    for i in reversed(range(n)):
        for slots in range(1,maximum+1):
            best[i][slots]=tuple(max(a,b+c) for a,b,c in zip(
                best[i+1][slots],vectors[labels[i]],best[i+1][slots-1]))
    nodes=0
    def branch(i,left,need):
        nonlocal nodes
        nodes+=1
        if nodes>cap or (deadline is not None and time.monotonic()>deadline):
            raise TimeoutError('Inconclusive. Resource bound reached.')
        if max(need)<=0:
            return ()
        if any(x>bound for x,bound in zip(need,best[i][left])):
            return None
        for j in range(i,n):
            label=labels[j]
            residual=tuple(x-y for x,y in zip(need,vectors[label]))
            result=branch(j+1,left-1,residual)
            if result is not None:
                return (label,*result)
        return None
    sizes=[]
    for k in range(maximum+1):
        before=nodes
        trial=branch(0,k,gains)
        sizes.append(nodes-before)
        if trial is not None:
            assert len(trial)==k
            return list(trial),sizes
    return None,sizes


def retained(rows,dates):
    omitted=set(dates)
    return {k:sum(v for t,v,_ in lots if t not in omitted) for k,lots in rows.items()}


def evaluate():
    deadline=time.monotonic()+25
    rows,prior=load()
    profits=retained(rows,[])
    summary={'full_sales':sum(map(len,rows.values())),'starting_cash':'8.00',
             'net_gain':{k:money(v) for k,v in profits.items()},'result':{}}
    for mode in ('common','union'):
        data=vectors(rows,mode)
        previous=prior[mode]
        assert len(data)==int(previous['eligible_days'])
        assert max(retained(rows,previous['dates'].split()).values())<=0
        witness,counts=solve(data,tuple(profits.values()),int(previous['fixed_prefix']),deadline=deadline)
        assert witness is not None and len(witness)>=int(previous['implied_lb'])
        assert len(witness)==len(set(witness)) and set(witness)<=data.keys()
        remaining=retained(rows,witness)
        assert max(remaining.values())<=0
        assert all(remaining[k]==profits[k]-sum(data[t][i] for t in witness) for i,k in enumerate(CELLS))
        assert all(max(retained(rows,[u for u in witness if u!=t]).values())>0 for t in witness)
        # Short certificate. The strongest possible subset for KuCoin base constrains all joint choices.
        order=sorted(data,key=lambda t:(-data[t][0],t))
        assert all(data[t][0]>0 for t in order[:len(witness)])
        trial=order[:len(witness)-1]
        residue=retained(rows,trial)
        swap=retained(rows,trial[:-1]+[order[len(trial)]])
        assert residue[CELLS[0]]>0 or (swap[CELLS[0]]>0 and max(residue.values())>0)
        summary['result'][mode]=dict(eligible_dates=len(data),prior_range=[int(previous['implied_lb']),
            int(previous['fixed_prefix'])],minimum=len(witness),witness=witness,
            dates_present={k:len({t for t,_,_ in lots}&set(witness)) for k,lots in rows.items()},
            cash_after={k:money(CASH+v) for k,v in remaining.items()},nodes_by_size_from_zero=counts,
            strongest_smaller_kucoin_base=trial,
            remaining_net_at_smaller={k:money(v) for k,v in residue.items()},
            best_alternative_kucoin_base_net=money(swap[CELLS[0]]),
            amounts={t:{k:money(v) for k,v in zip(CELLS,data[t])} for t in witness})
    assert time.monotonic()<=deadline
    return summary


def output():
    return (json.dumps(evaluate(),indent=2)+'\n').encode()

