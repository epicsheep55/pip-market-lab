"""PIP-391. Fixed calendar partitions of the nine frozen historical rules."""
from collections import Counter
from datetime import datetime
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCOPE = '7a61200dccd97437df8cb7a0f3fc8ad45ade89478b4b939acd0e77a7d624ca8c'
ARCHIVE = '145b4c60ab8f7fc8421aa5b269bdb66bd47a476409900f063f241fd1946e09a6'
SOURCE = HERE.parent/'round45/events.py'
if sha256(SOURCE.read_bytes()).hexdigest()!=ARCHIVE:
    raise ValueError('ledger source changed')
library = run_path(str(SOURCE))
need,guard,pinned,read,packed,table,digest = (library[k] for k in ('need','guard','pinned','read','packed','table','digest'))
RULES = library['RULES']
PANELS = library['PANELS']
OWNERS = ('extension','median_day','critic','breadth','drawdown','horizons','peer_drop','concentration','omit_jump')
CUTS = ('2025-08-01T00:00Z','2025-12-01T00:00Z','2026-04-01T00:00Z','2026-08-01T00:00Z','2026-12-01T00:00Z')
DATES = {key:(CUTS[i],CUTS[i+1]) for i,key in enumerate('ABCD')}
DATES['R'] = DATES['D']
PREVIOUS = {
    'robustness/round43/Months.csv':'61f4e60625ca4e7aaa1a63b7e59308fa4fa7bc48805b3fd6eb3dba0b29a046fc',
    'robustness/round44/Months.csv':'702b2eb69a5fec50a1377ba4dc9461b43729bb890b1efb46337d398f36954962',
    'robustness/round45/Checks.json':'85a2c03e1c66ecb9b1132eddc89b390a441f2a6efa8adbdc47a50926280e9c38',
}


def inputs():
    guard()
    pinned(HERE/'Scope.md',SCOPE)
    for name,expected in PREVIOUS.items():
        pinned(ROOT/name,expected)
    cases,accounts=library['load']()
    src=ROOT/'ideas/round43'
    agreement=json.loads(pinned(src/'Agreement.json',library['PINS']['r43']))
    for name in ('Renewals.csv','Reviews.csv'):
        pinned(src/name,agreement['files'][name])
    return cases,accounts


def net(rows):
    return sum((D(r['net']) for r in rows),D(0))


def peak(values):
    high=max([D(0),*values.values()])
    return (min(k for k,v in values.items() if v==high) if high>0 else '',high)


def dominant(rows):
    by_symbol=Counter()
    for r in rows:
        by_symbol[r['symbol']]+=D(r['net'])
    return peak(by_symbol)


def at(rows,cut):
    open_positions=[r for r in rows if r['entry']<cut<=r['exit']]
    pending=[r for r in rows if r['decision']<cut<=r['entry']]
    need(len(open_positions)+len(pending)<=1,'more than one commitment')
    before=[r for r in rows if r['exit']<cut]
    realized=D(before[-1]['settled']) if before else D(8)
    debit=sum((D(r['debit']) for r in open_positions),D(0))
    return realized, debit, len(pending), (open_positions or [{}])[0]


def measure(rows,label,top):
    start,end=DATES[label]
    initial,held_in,unpaid_in,carry=at(rows,start)
    final,held_out,unpaid_out,leaving=at(rows,end)
    sold=[r for r in rows if start<=r['exit']<end]
    entered=[r for r in rows if start<=r['entry']<end]
    movement=sum((D(r['credit']) for r in sold),D(0))-sum((D(r['debit']) for r in entered),D(0))
    gain=final-initial
    need(gain==net(sold) and movement==gain+held_in-held_out,'cash identity')
    inherited=net(r for r in sold if r['entry']<start)
    kept=net(r for r in sold if r['symbol']!=top)
    days=(datetime.fromisoformat(end)-datetime.fromisoformat(start)).days
    return dict(block=label,start=start[:10],end_exclusive=end[:10],days=days,sales=len(sold),
                buys=len(entered),net=gain,no_coin=kept,top_net=gain-kept,inherited=inherited,
                within=gain-inherited,settled_open=initial,settled_close=final,
                outstanding_in=held_in,outstanding_out=held_out,unpaid_in=unpaid_in,unpaid_out=unpaid_out,
                free_open=initial-held_in,free_close=final-held_out,free_change=movement,
                inherited_symbol=carry.get('symbol',''),inherited_entry=carry.get('entry',''),
                inherited_exit=carry.get('exit',''),out_symbol=leaving.get('symbol',''))


def results(cases,accounts):
    blocks,histories=[],[]
    for rule in RULES:
        for f,m in PANELS:
            main=(rule,'full',f,m)
            rows=cases[main]
            reset=cases[rule,'restart',f,m]
            top,amount=dominant(rows)
            need(D(accounts[main]['no_asset'])==8+net(rows)-amount,'wrong full coin')
            values={b:measure(reset if b=='R' else rows,b,top) for b in DATES}
            terms={b:values[b]['net'] for b in 'ABCD'}
            best,high=peak(terms)
            total=sum(terms.values())
            prior=sum(terms[b] for b in 'ABC')
            delta=terms['D']-values['R']['net']
            end_delta=total-values['R']['net']
            need(total==net(rows) and end_delta==prior+delta and
                 sum(values[b]['no_coin'] for b in 'ABCD')==total-amount,'history identity')
            key=dict(rule=rule,feed=f,micro=m)
            blocks.extend(dict(**key,top=top,**v) for v in values.values())
            histories.append(dict(**key,top=top,top_net=amount,net=total,cash=8+total,
                positive=sum(v>0 for v in terms.values()),empty=sum(values[b]['sales']==0 for b in 'ABCD'),
                flat=sum(v==0 for v in terms.values()),negative=sum(v<0 for v in terms.values()),
                best=best,best_net=high,no_best=total-high,no_coin=total-amount,
                positive_no_coin=sum(values[b]['no_coin']>0 for b in 'ABCD'),
                prior=prior,final_net=terms['D'],reset_net=values['R']['net'],delta=delta,
                inherited=values['D']['inherited'],within_delta=delta-values['D']['inherited'],end_delta=end_delta))
    return blocks,histories

