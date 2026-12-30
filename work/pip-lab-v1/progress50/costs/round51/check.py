"""PIP-400. Read-only verification of the four locked per-side charges."""
from decimal import Decimal as D, Inexact, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
from runpy import run_path
import csv, json, sys

HERE = Path(__file__).resolve().parent
P = HERE.parents[1]
OLD = P/'ideas/round47'
RULES = P.parent/'teams/quantity_hold/Rules.json'
OWNERS = dict(impulse='bind', breadth='marks', efficiency='entry', reversal='exit',
              separation='ledger', distance='controls', churn='delta', range_room='challenge', critic='audit')
START = dict(full='2025-08-01T00:00Z', restart='2026-08-01T00:00Z')
END = '2026-12-01T00:00Z'
FEEDS = ('kucoin','binance')


def sha(data):
    return sha256(data).hexdigest()


def encode(doc):
    return (json.dumps(doc, indent=2, sort_keys=True, allow_nan=False)+'\n').encode('ascii')


def manifest():
    if not (__debug__ and len(sys.argv)==1 and sys.version_info[:2]==(3,12)
            and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode):
        raise SystemExit('Use Python 3.12 -B -I -S without arguments')
    pins = {'Release.json': sha((OLD/'Release.json').read_bytes())}
    assert pins['Release.json'] == 'c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c'
    prior = json.loads((OLD/'Release.json').read_bytes())['files']
    for name in ('Plan.md Freeze.json breadth/Choices.csv critic/Choices.csv critic/Hours.csv '
                 'Accounts.csv Reviews.csv Sales.csv retest/Usage.csv').split():
        pins[name] = sha((OLD/name).read_bytes())
        assert prior[name] == pins[name], name
    rule_sha = sha(RULES.read_bytes())
    assert rule_sha == json.loads((OLD/'Freeze.json').read_bytes())['rules']
    method = ['Plan.md','replay.py','check.py'] + [f'{k}/{v}.py' for k,v in OWNERS.items()]
    return encode(dict(task='PIP-400', controls=[0,200], primary=600, extreme=30000,
                       pip388=pins, rules=rule_sha, method={n:sha((HERE/n).read_bytes()) for n in method}))


def table(rows):
    buf = StringIO(newline='')
    fields = list(rows[0])
    writer = csv.DictWriter(buf, fieldnames=fields, lineterminator='\n')
    writer.writeheader()
    for r in rows:
        assert set(r) == set(fields) and None not in r.values()
        writer.writerow({k:format(v,'f') if type(v) is D else v for k,v in r.items()})
    return buf.getvalue().encode('ascii')


def preflight():
    members = {k:run_path(str(HERE/k/(v+'.py'))) for k,v in OWNERS.items()}
    replay = run_path(str(HERE/'replay.py'))['replay']
    checks = {k:m['tests'](replay) if k=='range_room' else m['tests']() for k,m in members.items()}
    assert all(type(v) is int and v>0 for v in checks.values())
    return members, replay, checks


def compare(summary, accounts, reviews, sales):
    """Count the original caps violated by adding the incremental charge to fixed lots."""
    for row in summary:
        window, feed, old, new = (row[n] for n in ('window','feed','baseline','micro'))
        def index(rows, charge):
            return {r['decision']:r for r in rows
                    if (r['window'],r['feed'],r['micro']) == (window,feed,charge)}
        prior, later = index(sales,old), index(sales,new)
        tests = index(reviews,new)
        cash = {a['micro']:a['cash'] for a in accounts if (a['window'],a['feed'])==(window,feed)}
        assert cash[new]-cash[old] == row['net_delta']
        extra = D(new-old)/1_000_000
        hit = {t for t,r in prior.items() if r['debit']+extra > r['cap']}
        common = prior.keys() & later.keys()
        smaller = {t for t in common if later[t]['units'] < prior[t]['units']}
        assert hit & common <= smaller and len(smaller) == row['resized']
        assert all(prior[t]['units'] == later[t]['units'] for t in common-hit
                   if later[t]['cap'] == prior[t]['cap'])
        row.update(old_lots_over_original_cap=len(hit), retained_from_over_cap=len(hit & common))
        for outcome in ('close','open','busy'):
            row['lost_'+outcome] = sum(tests[t]['status']==outcome for t in prior.keys()-common)
        assert sum(row['lost_'+k] for k in ('close','open','busy')) == row['lost']
    assert sum(r['old_lots_over_original_cap'] for r in summary if r['micro']==200)==87


def build():
    seal = manifest()
    assert seal == (HERE/'Frozen.json').read_bytes()
    mods, replay, checks = preflight()
    choices = mods['impulse']['load'](P)
    bars = mods['breadth']['load'](P,choices)
    rules = {s:{k:D(v) for k,v in row.items()} for s,row in json.loads(RULES.read_bytes()).items()}
    accounts, reviews, sales = [], [], []
    with localcontext(prec=90) as ctx:
        ctx.traps[Inexact] = True
        for group in ((0,200),(600,30000)):
            for window,feed,micro in product(START, FEEDS, group):
                chosen = {k:v for k,v in choices.items() if k[0]==feed and k[1]>=START[window]}
                account, dates, lots = replay(window,feed,micro,chosen,bars,rules,END)
                assert not account['problem'] and len(dates)==len(chosen), account
                bound = D('.42')*D('1.001') + D(micro)/1_000_000
                too_small = [r for r in dates if r['cap']!='' and r['cap'] < bound]
                assert all(r['status']=='close' for r in too_small)
                account.update(min_possible_debit=bound, below_floor=len(too_small),
                               first_below=too_small[0]['decision'] if too_small else '')
                accounts.append(account)
                reviews.extend(dates)
                sales.extend(lots)
            if group==(0,200):
                controls = mods['distance']['check'](P,accounts,reviews,sales)
                assert controls['reviews']==9744 and controls['sales']==678
        independent = mods['critic']['check'](P,accounts,reviews,sales)
        summary, changes = mods['churn']['compare'](reviews,sales)
        compare(summary,accounts,reviews,sales)
    assert len(reviews)==19488 and len(accounts)==16 and len(summary)==20
    tables = dict(Accounts=accounts, Reviews=reviews, Sales=sales, Comparisons=summary, Changes=changes)
    products = {k+'.csv':table(rows) for k,rows in tables.items()}
    meta = dict(task='PIP-400', frozen=sha(seal), owners=['costs',*OWNERS], tests=checks,
                controls=controls, independent=independent, verified_hours=len(bars),
                rows={k:len(rows) for k,rows in tables.items()}, live_authority=False,
                historical_only=True, fresh_trades=0, files={k:sha(v) for k,v in products.items()})
    assert manifest()==seal
    return products, meta


def release(meta):
    return encode(dict(**meta, review=sha((HERE/'Review.md').read_bytes())))


if __name__ == '__main__':
    tables, data = build()
    for name, raw in tables.items():
        assert (HERE/name).read_bytes()==raw, name
    raw = release(data)
    assert (HERE/'Release.json').read_bytes()==raw
    print('PIP-400 verified', data['rows'], 'synthetic checks', sum(data['tests'].values()))
    print('Release SHA-256',sha(raw))
