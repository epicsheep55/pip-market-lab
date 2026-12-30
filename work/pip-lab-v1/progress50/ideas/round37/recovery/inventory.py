"""Daily price-key inventory only. No balances, proceeds, scores or price loaders."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import datetime as dt, timedelta
from decimal import Decimal as D
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('Use Python 3.12 -B -I -S')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
H = timedelta(hours=1)
L = dt.fromisoformat('2025-08-01T00:00Z')
R = dt.fromisoformat('2026-08-01T00:00Z')
U = dt.fromisoformat('2026-12-01T00:00Z')
FEEDS, FEES = ('kucoin','binance'), ('0','200')
PINS = {}


def checked(file, pin):
    assert PINS.setdefault(file,pin) == pin
    b = (ROOT/file).read_bytes()
    assert hashlib.sha256(b).hexdigest() == pin, file
    return b


def fields(file, pin):
    # Project only appointment identity and eligibility labels. Leave all economics opaque.
    names = ('period decision_utc decision symbol feed signal execution venue micro state status '
             'extended renewals plurality cap entry exit first_exit origin').split()
    records = csv.reader(io.StringIO(checked(file,pin).decode('utf-8-sig')),strict=True)
    columns = {k:i for i,k in enumerate(next(records)) if k in names}
    for record in records:
        yield {k:record[i] for k,i in columns.items()}


def terms():
    pins = []
    for round_id, sha in [('31','9d1b1eab1644da15a9179488523e1cd24c36bb5926c7c09c896a0884de767182'),
                          ('35','a668167542e56d62bebdfdd6d433f906c1bbbe6b22979c8c2e21f64ed83cf310')]:
        manifest = json.loads(checked('ideas/round'+round_id+'/Freeze.json',sha))['inputs']
        name = 'ideas/round'+round_id+'/recovery/Pins.json'
        table = json.loads(checked(name,manifest[name]))
        for key in ('source/Accounts.csv','source/Receipt.json','source/Agreement.json','source/Picks.csv',
                    'ideas/round25/recovery/Controls.csv','evidence/round21/calculator/Passive.csv',
                    'evidence/round21/calculator/Accounts.csv','robustness/round29/Opportunities.csv',
                    'robustness/round29/Prices.json'):
            assert table[key] == manifest[key]
            checked(key,table[key])
        pins.append(manifest)
    p = dict(pins[-1])
    for folder,sha in [('ideas/round25/', 'da377de3f68d1d13aa03a43f44ed0e0b032cde79aa44936bd9453e4bfc09ee5c'),
                       ('ideas/round27/', '4dae1f42bc6f1bf52d2aac6e2b3e6a1dcdca05a9e3c0ef607e1ef166939300a7')]:
        prior = json.loads(checked(folder+'Release.json',sha))['files']
        assert prior['Sales.csv'] == p[folder+'Sales.csv']
        assert prior['Reviews.csv'] == pins[0][folder+'Reviews.csv']
        p[folder+'Reviews.csv'] = prior['Reviews.csv']
    for file in ('source/Plan.md','source/Cost-inputs.json','source/costs.py','continuation/day.py',
                 '../teams/quantity_hold/Rules.json','../teams/quantity_hold/replay.py',
                 'ideas/round27/retest/daycache.py','ideas/round35/recovery/Reuse.csv'):
        checked(file,p[file])
    for file, sha in json.loads(checked('source/Cost-inputs.json',p['source/Cost-inputs.json'])).items():
        checked(file,sha)
    proof = json.loads(checked('ideas/round29/Release.json',
                               '63e3afdafebb467b1db4d8470bcacf0bd840f6d14bf36842648d8f6256e34f48'))['files']
    checked('ideas/round29/retest/primary.py', proof['retest/primary.py'])
    checked('ideas/round37/Plan.md','819693394e32e5f353533e872a59458520f0894d910c050e5816bb36ce1bc1e5')
    return p


def inventory():
    p = terms()
    prior = {}
    clock = {}
    def add(r, feed, level, first=False):
        stamp = r['decision']
        when = clock.setdefault(stamp,dt.fromisoformat(stamp))
        if r['micro'] not in FEES or not L <= when < U - 25*H:
            return
        assert feed in FEEDS and D(r.get('cap','.62')) == D('.62')
        key = feed,r['micro'],stamp,r['symbol']
        status = r.get('status',r.get('state','ok'))
        assert status in ('close','open','ok')
        if status == 'ok':
            entry = dt.fromisoformat(r['entry'])
            end = dt.fromisoformat(r['first_exit' if first else 'exit'])
            assert entry == when+H and entry <= end <= when + 25*H < U
        assert level.setdefault(key,status) == status, key
    def ledger(folder):
        status = {}
        for name in ('Sales.csv','Reviews.csv'):
            file = folder+'/'+name
            for r in fields(file,p[file]):
                if name == 'Sales.csv':
                    if int(r.get('extended','0')):
                        continue
                elif r['status'] not in ('close','open'):
                    continue
                add(r,r.get('feed',r.get('execution')),status)
        return status
    def merge(other):
        for k,status in other.items():
            assert prior.setdefault(k,status) == status, k
    merge(ledger('source'))
    merge(ledger('ideas/round25'))
    assert len(prior)==2514
    next27 = ledger('ideas/round27')
    assert len(next27)==1880
    old = {}
    wanted = {(r['decision_utc'],r['plurality']) for r in fields('support/Choices.csv',
              '2bbc9608099430656d5bf3ea01899ed7f33a27c0678bce7e9e42f0d52b4a4200')
              if r['period']=='later' and r['plurality']}
    for r in fields('timing/Opportunities.csv','08a4f1993ead3b8ef884fb821a061ad7004e2c7fb96d2814a102c996a65b8334'):
        if r['venue']=='later':
            add(r,'kucoin',old)
    for file,pin in (
        ('support/Sales.csv','e63cbe4895ad8e0232d2da4846990e5c5c8dfb70971c58eeb46972b3d4ce7b33'),
        ('Sales.csv','bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925'),
        ('affordable/Sales.csv','61e296cd969c585dbe2a8b182382cfd5a1e35352c36c77d6559177fe0021eeb0')):
        for r in fields(file,pin):
            if r.get('period')!='early' and (r['decision'],r['symbol']) in wanted:
                add(r,'kucoin',old)
    for file,pin in (
        ('support/Limited-sales.csv','f55d5b07e067bda0610668583efd95076048abf3d8c3112f9fa70604a9d42e4c'),
        ('continuation/Sales.csv','7846906e047715d9b6daff3ceb7a7aa42ca9ac6249b90a2e9be1e827aba391e4'),
        ('continuation/Missing-sales.csv','c5b73975c86d88cc96a7088a4d75f853c19627356424871b62ebd0934d41a968'),
        ('feasible/Sales.csv','74ab84d5af237b6bece50a836f07a043a779b0a0f9bf28086cadd36f58ba72c7')):
        for r in fields(file,pin):
            first = file=='continuation/Sales.csv'
            if r['period']!='early' and (first or not int(r.get('extended',r.get('renewals','0')))):
                add(r,'kucoin',old,first)
    for r in fields('continuation/Reviews.csv','b36c39212a3856f5d515a51fa3bffbcaa508447ac3432a560ac3d4cf1ac362d2'):
        if r['period']!='early' and r['state'] in ('close','open'):
            add(r,'kucoin',old)
    for r in fields('transfer/Sales.csv','b0b6ecceba31fa2cdeefca60629721338690fbbcb1b4e845b187c2ccb8040f8a'):
        if r['period'] in ('shared_a','shared_b'):
            add(r,'kucoin' if r['period']=='shared_a' else 'binance',old)
    assert len(old)==9666
    merge(old)
    assert len(prior)==11022
    merge(next27)
    assert len(prior)==11024
    stock = set(prior)
    extra = {}
    f = 'robustness/round29/Opportunities.csv'
    for r in fields(f,p[f]):
        key = r['feed'],r['micro'],r['decision'],r['symbol']
        assert key not in extra
        assert (key not in stock) == (r['origin']=='new')
        add(r,r['feed'],extra)
    assert len(extra)==3560
    merge(extra)
    assert len(prior)==11635
    return stock,set(extra),prior


def schedule():
    base = 'ideas/round37/breadth/'
    receipt = json.loads(checked(base+'Receipt.json',
        '3da68f77424482b638950daae8e6d919a655c2214353e5acda9d16528f785270'))
    checked(base+'Freeze.json',receipt['freeze'])
    content = checked(base+'Choices.csv',receipt['files']['Choices.csv'])
    records = csv.DictReader(io.StringIO(content.decode('utf-8-sig')),strict=True)
    assert records.fieldnames == ['decision',*FEEDS]
    selected = {}
    for i,row in zip(range((U-L)//(6*H)),records,strict=True):
        d = L + i*6*H
        assert row['decision'] == d.strftime('%Y-%m-%dT%H:%MZ')
        assert all(row[f] in ('','BNB','BTC','ETH','SOL','TAO','XRP','ZEC') for f in FEEDS)
        selected[d] = row
    assert len(selected) == 1948
    return selected


def coverage(stock, shared, prior, selected):
    summary, gaps = [], []
    for w, start in [('full',L),('restart',R)]:
        for f in FEEDS:
            for fee in FEES:
                candidates = [(f,fee,row['decision'],row[f]) for d,row in selected.items()
                              if d >= start and row[f] and d + 25*H < U]
                late = sum(bool(row[f]) for d,row in selected.items() if d >= start and d + 25*H >= U)
                keys = set(candidates)
                assert len(keys) == len(candidates)
                expected = len(keys & stock) + len(keys & (shared-stock))
                assert expected == len(keys & prior.keys())
                summary.append((w,f,fee,len(keys),late,len(keys&stock),len(keys&shared),
                                len(keys&(shared-stock)),expected,len(keys)-expected))
                if w == 'full':
                    gaps.extend([(*k,'0.62') for k in sorted(keys-prior.keys())])
    assert len(gaps) == len(set(gaps)) == sum(r[-1] for r in summary if r[0]=='full')
    return summary,gaps


def table(header, records):
    buf=io.StringIO(newline='')
    w=csv.writer(buf,lineterminator='\n')
    w.writerow(header.split())
    w.writerows(records)
    return buf.getvalue()


def save(name, text):
    file = HERE/name
    if sys.argv[1:] == ['--save'] and not file.exists():
        with file.open('xb') as f:
            f.write(text.encode('utf8'))
    if file.exists():
        assert file.read_bytes() == text.encode('utf8'), name


if __name__ == '__main__':
    stock,shared,prior = inventory()
    summary,gaps = coverage(stock,shared,prior,schedule())
    view = table('window feed micro in_horizon late stock_match PIP337_match PIP337_added unique_match potential_gaps',summary)
    print(view)
    save('Coverage.csv',view)
    save('Gaps.csv',table('feed micro decision symbol cap',gaps))
    save('Pins.json',json.dumps(PINS,sort_keys=True,indent=2)+'\n')
