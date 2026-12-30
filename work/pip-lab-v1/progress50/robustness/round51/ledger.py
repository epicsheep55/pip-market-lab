"""PIP-404 — fixed PIP-388 histories and earlier identity results. No repricing."""
from collections import defaultdict
import csv
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1]/'ideas/round47'
PRIOR = HERE.parent/'round49'
WINDOWS = ('full','restart')
FEEDS = ('kucoin','binance')
COSTS = ('0','200')
KEYS = tuple(product(WINDOWS,FEEDS,COSTS))
CASH = D('8')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))


def key(row):
    return row['window'],row['feed'],row['micro']


def profit(row):
    return D(row['credit']) - D(row['debit'])


def archive():
    assert digest(HERE/'Scope.md') == '8551bedcc8d85490d9b3ca3e743f35fcdab53cb4e83ac4e4698fb5b72a7435b6'
    assert digest(HERE.parent/'round45/Scope.md') == '89d0ab1967b4449b1b40d7dbcc8b5b152599c2c17f668f4fb829e57e08c09d79'
    assert digest(PRIOR/'Seal.json') == '82e79e9a3194e007ac62b8df84ece9b8e50be612de6b469fd90125920140879b'
    seal = json.loads((PRIOR/'Seal.json').read_bytes())
    for name in ('Checks.json','Windows.csv','breadth/Note.md','Review.md'):
        assert digest(PRIOR/name) == seal[name]
    prior = json.loads((PRIOR/'Checks.json').read_bytes())
    net = {(r['feed'],r['micro']):D(r['net']) for r in read(PRIOR/'Windows.csv') if r['start']=='2026-08'}
    assert digest(SOURCE/'Release.json') == 'c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c'
    assert digest(SOURCE/'Agreement.json') == '2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a'
    release, agreement = (json.loads((SOURCE/f).read_bytes()) for f in ('Release.json','Agreement.json'))
    assert release['agreement'] == digest(SOURCE/'Agreement.json')
    assert release['restart_reused_sales'] == prior['restart_repeats'] == 96
    for obj in (release,agreement):
        assert obj['verified'] == {'Accounts':8,'Reviews':9744,'Sales':678}
        assert obj['passed'] is False and obj['accepted_for_live_use'] is False
        for name in ('Accounts.csv','Sales.csv'):
            assert digest(SOURCE/name) == obj['files'][name]
    accounts = read(SOURCE/'Accounts.csv')
    balances = {key(r):r for r in accounts}
    assert len(accounts)==8 and set(balances)==set(KEYS)
    groups = {k:[] for k in KEYS}
    for r in read(SOURCE/'Sales.csv'):
        groups[key(r)].append(r)
    for k, rows in groups.items():
        acct = balances[k]
        assert not acct['problem'] and not any(D(acct[x]) for x in ('missing','unresolved','outstanding_debit'))
        assert len(rows)==int(acct['sales'])
        assert sum(profit(r)>0 for r in rows)==int(acct['positive'])
        balance, available = CASH, ('2025' if k[0]=='full' else '2026')+'-08-01T00:00Z'
        for row in rows:
            assert available <= row['entry'] <= row['exit'] < '2026-12-01T00:00Z'
            assert row['entry'].endswith('Z') and row['exit'].endswith('Z')
            assert profit(row)==D(row['net'])
            balance += profit(row)
            assert balance==D(row['settled'])
            available = row['exit']
        assert balance==D(acct['cash'])==D(acct['remaining_cash'])
        assert balance - max([D(),*map(profit,rows)])==D(acct['no_best'])
        assert balance>CASH
        if k[0]=='restart':
            assert balance-CASH==net[k[1:]]
    assert sum(len(g) for k,g in groups.items() if k[0]=='full')==prior['full_sale_rows']==582
    assert sum(len(g) for k,g in groups.items() if k[0]=='restart')==prior['restart_repeats']
    return groups


def days(rows):
    amounts = defaultdict(D)
    for row in rows:
        amounts[row['entry'][:10]] += profit(row)
    return dict(amounts)


def panel_keys(window,charge):
    return [k for k in KEYS if window==k[0] and charge in ('all',k[2])]


def drop(rows, kind):
    """Top-k proof against exact retained totals, including negative members of a date."""
    if kind=='sale':
        assert len({r['entry'] for r in rows})==len(rows)
        values={r['entry']:profit(r) for r in rows}
    else:
        assert kind=='date'
        values=days(rows)
    ordered=sorted((k for k,v in values.items() if v>0),key=lambda k:(-values[k],k))
    net = sum(values.values(),D())
    before=net
    used=[]
    for k in ordered:
        if net<=0:
            break
        before,net=net,net-values[k]
        used.append(k)
    assert net<=0 and (before>0 or not used)
    cutoff=values[used[-1]] if used else None
    return dict(k=len(used),before=before,after=net,items=used,
                tie_n=sum(v==cutoff for v in values.values()),
                tie_used=sum(values[k]==cutoff for k in used))

