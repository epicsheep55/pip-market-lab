"""PIP-365. Identify exact daily keys and missing appointments without pricing them."""
import csv
import hashlib
import io
import json
import runpy
import sys
from collections import Counter
from datetime import datetime as dt, timedelta
from decimal import Decimal as D, getcontext
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('Use Python 3.12 -B -I -S')
getcontext().prec = 50
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
H = timedelta(hours=1)
L, R, U = [dt.fromisoformat(s+'T00:00Z') for s in ('2025-08-01','2026-08-01','2026-12-01')]
FEEDS = ('kucoin','binance')
FEES = ('0','200')
NAMES = ('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
PINS = {}


def checked(file,pin):
    data = (ROOT/file).read_bytes()
    assert hashlib.sha256(data).hexdigest() == PINS.setdefault(file,pin) == pin, file
    return data


def rows(file,pin):
    return csv.DictReader(io.StringIO(checked(file,pin).decode('utf8')),strict=True)


def calendar():
    b = 'ideas/round39/breadth/'
    certificate = json.loads(checked(b+'Receipt.json','69c01342a9a0027b4bd9e9915c521181073ca9b7d65d0a0c1443936cea5cb3de'))
    checked('ideas/round39/Plan.md','9ccd39e58b98f54f54b2b3ca6657a01fa7145c066d28c4e0eef1e6a1b087d809')
    source = rows('source/Picks.csv',certificate['inputs']['Picks.csv'])
    expected, excluded = {}, []
    for i,r in zip(range((U-L)//(6*H)),source,strict=True):
        d = L + i*6*H
        assert r['decision'] == d.strftime('%Y-%m-%dT%H:%MZ')
        for f in FEEDS:
            if not r[f]:
                continue
            assert r[f] in NAMES
            if d + 25*H >= U:
                excluded.append((f,r['decision']))
            else:
                expected[f,r['decision']] = r[f]
    offered = {}
    for r in rows(b+'Schedule.csv',certificate['files']['Schedule.csv']):
        pair = r['feed'],r['decision']
        assert pair not in offered and int(r['restart']) == (dt.fromisoformat(pair[1]) >= R)
        offered[pair] = r['symbol']
    assert not excluded and offered == expected and len(expected)==1780
    keys = {(f,m,t,s) for f,t in expected for m in FEES for s in NAMES}
    winners = {(f,m,t,s) for (f,t),s in expected.items() for m in FEES}
    assert len(keys)==24920 and len(winners)==3560
    return keys,winners


def previous(keys,winners):
    base = 'ideas/round37/'
    pins = json.loads(checked(base+'Release.json','5bde6a05dde7eb42101d04f8d643d4a8c989ab5818f5dbf921ae2fc09e6a10ca'))['files']
    audit = base+'recovery/inventory.py'
    checked(audit,pins['recovery/inventory.py'])
    old = runpy.run_path(str(ROOT/audit))
    stock,shared,status = old['inventory']()
    for name,pin in old['PINS'].items():
        assert PINS.setdefault(name,pin)==pin
    assert len(stock)==11024 and shared == winners and len(shared-stock)==611
    receipt = json.loads(checked(base+'retest/Receipt.json',pins['retest/Receipt.json']))
    assert receipt['new_hash'] == pins['retest/New.csv']
    gap37 = {(r['feed'],r['micro'],r['decision'],r['symbol']) for r in
             rows(base+'recovery/Gaps.csv',pins['recovery/Gaps.csv']) if D(r['cap'])==D('.62')}
    r37 = set()
    for r in rows(base+'retest/New.csv',receipt['new_hash']):
        key = r['feed'],r['micro'],r['decision'],r['symbol']
        assert D(r['cap']) == D('.62') and key in gap37 and key not in status and key not in r37
        assert r['status'] in ('ok','close','open')
        if r['status']=='ok':
            times(r)
        status[key] = r['status']
        r37.add(key)
    assert len(r37)==receipt['new_keys']==1031
    assert len(status)==12666
    layers = {'stock':keys&stock, 'PIP337':keys&(shared-stock), 'R37':keys&r37}
    return layers,status


def times(r):
    d = dt.fromisoformat(r['decision'])
    entry,exit_time = dt.fromisoformat(r['entry']),dt.fromisoformat(r['exit'])
    assert d+H == entry <= exit_time <= d+25*H < U
    assert r['reason'] == ('time' if exit_time==d+25*H else 'stop')


def additional(keys,status):
    proof = json.loads(checked('timing/Calendar.json','b63748816189f5563a896dbc0105b6f12a7e524372ddf3bebcb6b8347ef3d4eb'))
    pins = proof['inputs']['source']
    rules = json.loads(checked('../teams/quantity_hold/Rules.json',
        '92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e'))
    supplement, records, matches = {}, {}, Counter()
    for file in ('Sales.csv','affordable/Sales.csv','support/Sales.csv'):
        assert pins[file] == PINS[file]
        for line,r in enumerate(rows(file,pins[file]),2):
            k = 'kucoin',r['micro'],r['decision'],r['symbol']
            if r.get('period')=='early' or k not in keys or k in status:
                continue
            assert r.get('period','later') in ('later','recent')
            times(r)
            rule = {n:D(x) for n,x in rules[r['symbol']].items()}
            q,buy,sell,debit = (D(r[n])for n in ('units','buy','sell','debit'))
            assert min((D(r['settled'])-D(r['net']))/10,D('.62')) == D('.62'), ('cap',file,line)
            assert q % rule['step'] == 0 and rule['minimum'] <= q <= rule['maximum']
            for px in (buy,sell):
                assert px % rule['tick'] == 0
                assert max(rule['quote_min'],rule['min_funds']) <= q*px <= rule['quote_max']
            assert q*buy >= D('.42') and debit == q*buy*D('1.001') + D(k[1])/1000000
            assert debit <= D('.62') < debit+rule['step']*buy*D('1.001')
            # Compare recorded identity across duplicates. No new sale amount is derived.
            signature = (r['entry'],r['exit'],r['reason'],
                         *(D(r[n])for n in ('units','buy','sell','debit','credit','net','gross')))
            assert records.setdefault(k,signature) == signature, ('conflict',k)
            matches[file] += 1
            supplement.setdefault(k,(file,line,'ok'))
    feasible = json.loads(checked('feasible/Receipt.json',json.loads(
        checked('feasible/Agreement.json',PINS['feasible/Agreement.json']))['first']))
    for r in rows('feasible/Reviews.csv',feasible['files']['Reviews.csv']):
        if r['period']=='early' or r['status'] not in ('close','open'):
            continue
        k = 'kucoin',r['micro'],r['decision'],r['symbol']
        if k in keys:
            assert status.get(k) == r['status'], ('check refusal',k)
    first = json.loads(checked('ideas/round15/Agreement.json','5732aecac69e87458e6268246e0257ed8a5a9e2a367b833ef0f343b303f2240a'))
    for r in rows('ideas/round15/Results.csv',first['results']):
        assert ('kucoin',r['micro'],r['decision'],r['symbol']) not in keys
    quantity = '../teams/quantity_hold/'
    receipt = json.loads(checked(quantity+'Receipt.json','03eba4e1876656982c9d6ef1336c747e29bea9b422178a260b3152fc6f029015'))
    checked(quantity+'Plan.md','64d5e5042c73fe323eb961c568b81098ea50d4a29a6af5ae90ba9085b7e8eb6a')
    checked(quantity+'replay.py','361d571f590a83d4176f49261c1df246f770e059528aa49a40a4c421262bb7f4')
    assert receipt['outputs']['Rules.json'] == PINS[quantity+'Rules.json']
    file = quantity+'Reviews.csv'
    for line,r in enumerate(rows(file,receipt['outputs']['Reviews.csv']),2):
        if not r['case'].endswith('/10/lot') or r['stage'] not in ('close','open'):
            continue
        k = 'kucoin','0',r['decision_utc'],r['symbol']
        if k not in keys or D(r['cap']) != D('.62'):
            continue
        rule = {n:D(x) for n,x in rules[r['symbol']].items()}
        q,price = D(r['units']),D(r['price'])
        assert q*price == D(r['principal']) and price % rule['tick'] == 0
        assert q % rule['step'] == 0 and q*price*D('1.001') <= D('.62') < (q+rule['step'])*price*D('1.001')
        assert (q<rule['minimum'] and r['disposition']=='base_min') or (q*price<D('.42') and r['disposition']=='lot_floor')
        if k in status:
            assert status[k] == r['stage'],('conflicting review',k)
            continue
        assert supplement.setdefault(k,(file,line,r['stage']))[2] == r['stage']
        matches[file] += 1
    print('Additional matching records',dict(matches))
    return supplement


def table(columns, records):
    buf = io.StringIO(newline='')
    w = csv.writer(buf,lineterminator='\n')
    w.writerow(columns.split())
    w.writerows(records)
    return buf.getvalue()


def save(name, content):
    path = HERE/name
    if sys.argv[1:] == ['--save'] and not path.exists():
        with path.open('xb') as f:
            f.write(content.encode('utf8'))
    if path.exists():
        assert path.read_bytes() == content.encode('utf8'), name


if __name__ == '__main__':
    keys,winners = calendar()
    layers, status = previous(keys,winners)
    extra = additional(keys,status)
    layers['added_sales'] = {k for k,v in extra.items() if v[2]=='ok'}
    layers['added_refusals'] = extra.keys() - layers['added_sales']
    known = set.union(*layers.values())
    assert known <= keys and sum(map(len,layers.values())) == len(known)
    assert winners <= known and len(winners) == 3560
    gaps = keys - known
    results = []
    for w,start in [('full',L),('restart',R)]:
        for f in FEEDS:
            for m in FEES:
                scope = {k for k in keys if k[:2]==(f,m) and dt.fromisoformat(k[2]) >= start}
                assert len(scope & winners)*7 == len(scope)
                results.append((w,f,m,len(scope),len(scope&winners),
                    *(len(scope&group) for group in layers.values()),len(scope&known),len(scope&gaps)))
    summary = table('window feed micro possible winners stock PIP337 R37 added_sales added_refusals known gaps',results)
    print(summary,'total',len(keys),'known',len(known),'gaps',len(gaps))
    save('Coverage.csv',summary)
    save('Supplement.csv',table('feed micro decision symbol cap source line status',
         ((*k,'0.62',*extra[k]) for k in sorted(extra))))
    save('Gaps.csv',table('feed micro decision symbol cap',((*k,'0.62') for k in sorted(gaps))))
    save('Pins.json',json.dumps(PINS,indent=2,sort_keys=True)+'\n')
