"""PIP-384. Event and timing dependence on the nine unchanged funded histories."""
from collections import Counter, defaultdict
from decimal import Decimal as D
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCOPE = '89d0ab1967b4449b1b40d7dbcc8b5b152599c2c17f668f4fb829e57e08c09d79'
NINTH = '9a4ef0b4e93e197f31d48e90f6fd9f090d27238ed31a6a8afc474b982c3e4fa9'
PRIOR = '165e9f3e6c5df0a690fd029d1cb9b70f0dc1741a8da1e655bdb3fcc0a739188a'
FINAL = '8d0ad37336e3dad80ca6a93e9b0de677ae20a9bc36eb1a67e2474c7fb27e0027'
OWNERS = ('breadth','concentration','critic','drawdown','extension','horizons','median_day','omit_jump','peer_drop')
path = HERE.parent/'round43/settlement.py'
if sha256(path.read_bytes()).hexdigest()!=PRIOR:
    raise ValueError('prior reader changed')
old = run_path(str(path))
guard,need,pinned,read,digest,packed,table = (old[n] for n in ('guard','need','pinned','read','digest','packed','table'))
RULES = (*old['RULES'],'r43')
PANELS = tuple(product(old['FEEDS'],old['FEES']))
PANEL_IDS = tuple('|'.join(k) for k in PANELS)
PINS = dict(old['PINS'],r43=FINAL)


def load():
    guard()
    pinned(HERE/'Scope.md',SCOPE)
    ops = json.loads(pinned(ROOT/'ops/Ninth.json',NINTH))
    need(not ops['live_authority'],'unexpected authority')
    cases,accounts = old['inputs']()
    src = ROOT/'ideas/round43'
    records = json.loads(pinned(src/'Agreement.json',FINAL))
    for row in read(pinned(src/'Accounts.csv',records['files']['Accounts.csv'])):
        key = ('r43',row['window'],row['feed'],row['micro'])
        need(key not in cases,'repeated account')
        cases[key],accounts[key]=[],row
    for row in read(pinned(src/'Sales.csv',records['files']['Sales.csv'])):
        cases['r43',row['window'],row['feed'],row['micro']].append(row)
    for k in cases:
        if k[0]=='r43':
            old['reconcile'](k,cases[k],accounts[k])
    for rule in RULES[1:]:
        name='ideas/round'+rule[1:]+'/Accounts.csv'
        pinned(ROOT/name,ops['inputs'][name])
    controls = json.loads(pinned(ROOT/'evidence/round41/Cases.json',ops['inputs']['evidence/round41/Cases.json']))
    need(set(cases)==set(product(RULES,('full','restart'),old['FEEDS'],old['FEES'])),'missing case')
    for (r,w,f,m),account in accounts.items():
        ref = D(controls['|'.join((w,f,m))]['cash'])
        need(D(account['cash' if r=='daily' else 'control'])==ref,'control mismatch')
    for w in ('full','restart'):
        n = sum(D(a['cash'])>8 for k,a in accounts.items() if k[1]==w)
        need(n==ops['stats']['0'][w]['counts']['cash'],'summary mismatch')
    need(sum(map(len,cases.values()))==6762,'incomplete sales')
    return cases,accounts


def contribution(row):
    return D(row['credit'])-D(row['debit'])


def support(cases):
    # Each cell below is one rule in one feed/fee combination. Never pool account gains.
    evidence = {level:defaultdict(dict) for level in ('endpoints','entries','days')}
    for (r,w,f,m),rows in cases.items():
        if w!='full':
            continue
        for row in rows:
            if row['symbol']!='ZEC':
                continue
            for level,identifier in (('endpoints',row['entry']+'|'+row['exit']),
                                     ('entries',row['entry']),('days',row['entry'][:10])):
                by_case=evidence[level][identifier]
                key = (r,f,m)
                need(level=='days' or key not in by_case,'duplicate trade in one account')
                by_case[key]=by_case.get(key,D(0))+contribution(row)
    return evidence


def ballots(raw,panel):
    panels = PANELS if panel=='global' else (tuple(panel.split('|')),)
    present = [r for r in RULES if all((r,f,m) in raw for f,m in panels)]
    amounts = {r:min(raw.get((r,f,m),D(0)) for f,m in panels) for r in RULES}
    winners = [r for r,v in amounts.items() if v>0]
    return present,winners,median(amounts.values())


def rank(candidates):
    eligible = [item for item in candidates if item[1]>=2 and item[2]>0]
    leader = min(eligible,key=lambda i:(-i[2],-i[1],i[0])) if eligible else None
    positive = [item for item in candidates if item[1]>0]
    broad = min(positive,key=lambda i:(-i[1],-i[2],i[0])) if positive else None
    return (leader[0] if leader else '',broad[0] if broad else '')


def ledger(evidence):
    output,summary,dates = [],[],{}
    for panel in (*PANEL_IDS,'global'):
        for level,entities in evidence.items():
            counts,won = Counter(),Counter()
            pool = []
            for identity,raw in sorted(entities.items()):
                present,winners,value = ballots(raw,panel)
                if panel!='global' and not present:
                    continue
                counts[len(present)]+=1
                won[len(winners)]+=1
                pool.append((identity,len(winners),value))
                output.append(dict(panel=panel,level=level,identity=identity,participating=len(present),
                                   positive=len(winners),median=value,rules=' '.join(present),
                                   winning_rules=' '.join(winners)))
            leader,broad = rank(pool)
            if level=='days':
                dates[panel] = dict(date=leader,broadest=broad)
            summary.append(dict(panel=panel,level=level,union=len(pool),at_least_one=sum(counts.values())-counts[0],
                                traded_all=counts[9],won_all=won[9],max_traded=max(counts),max_won=max(won),
                                at_least_two_winners=sum(n for i,n in won.items() if i>=2),
                                median_leader=leader,broadest=broad))
    return output,summary,dates


def omission(rows,date,zec_only=True):
    return sum((contribution(row) for row in rows if row['entry'][:10]==date and
                (not zec_only or row['symbol']=='ZEC')), D(0))


def accounts_table(cases,accounts,dates):
    output=[]
    for (r,w,f,m),rows in cases.items():
        if w!='full':
            continue
        cash = D(accounts[r,w,f,m]['cash'])
        by_day=defaultdict(D)
        zec = [s for s in rows if s['symbol']=='ZEC']
        for s in zec:
            by_day[s['entry'][:10]]+=contribution(s)
        best,high = old['strongest'](by_day)
        common=dates['global']['date']
        widest=dates['global']['broadest']
        local=dates[f+'|'+m]['date']
        z = sum(by_day.values(),D(0))
        need(cash-z==D(accounts[r,w,f,m]['no_zec']),'ZEC contribution mismatch')
        output.append(dict(rule=r,feed=f,micro=m,sales=len(rows),cash=cash,zec_sales=len(zec),
                           zec_wins=sum(contribution(s)>0 for s in zec),zec_days=len(by_day),
                           zec_positive_days=sum(x>0 for x in by_day.values()),zec=z,without_zec=cash-z,
                           best_date=best,best_value=high,without_best=cash-high,
                           panel_date=local,panel_value=omission(rows,local),without_panel=cash-omission(rows,local),
                           common_date=common,common_value=omission(rows,common),without_common=cash-omission(rows,common),
                           without_entire_date=cash-omission(rows,common,False),broadest=widest,
                           without_broadest=cash-omission(rows,widest)))
    return output

