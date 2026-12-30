"""Read only the plan, locks, source registers and published output tables."""

import csv
import hashlib
import json
import sys
from datetime import datetime, UTC
from pathlib import Path
from arithmetic_action import FEES, F, Position, simulate, timely, end_session, SEED
from merger import from_register, Merger

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
GROUPS = {'early': range(2005, 2008), 'middle': range(2008, 2011), 'late': range(2011, 2015)}
YEARS = set(range(2006, 2016))
FILES = {}


def read(name):
    data = (BASE / name).read_bytes()
    FILES[name] = hashlib.sha256(data).hexdigest()
    return data.decode('utf-8-sig')


def table(name, keys):
    cells = {}
    for row in csv.DictReader(read(name).splitlines(keepends=True)):
        assert None not in row and None not in row.values(), (name, row)
        key = tuple(int(row[field]) for field in keys)
        assert key not in cells, (name, 'duplicate', key)
        cells[key] = row
    return cells


def lock(file, receipt):
    read(file)
    record = json.loads(read(receipt))
    assert record['sha256'].lower() == FILES[file], file
    stamp = datetime.fromisoformat(record['utc'])
    assert stamp.tzinfo and stamp.utcoffset().total_seconds() == 0
    return stamp


def source_checks():
    protocol = lock('Plan.md', 'Freeze.json')
    chosen = {}
    for block, years in GROUPS.items():
        file = f'{block}/Selections.csv'
        assert lock(file, f'{block}/SelectionLock.json') > protocol
        cells = table(file, ('signal_year', 'rank'))
        assert set(cells) == {(y, n) for y in years for n in range(1, 4)}
        for y in years:
            picks = [cells[y, n] for n in range(1, 4)]
            if not any(r['ticker'] for r in picks):
                assert all(not r['issuer'] and not r['published'] for r in picks)
            else:
                assert len({r['ticker'] for r in picks}) == 3
                assert len({(r['url'], r['published'], r['search_pass']) for r in picks}) == 1
                for r in picks:
                    assert all(r[k] for k in ('ticker', 'issuer', 'basis', 'url'))
                    assert r['url'].startswith(('http://','https://'))
                    assert timely(y, r['published'], r['as_of']), r
                    assert int(r['search_pass']) in (1, 2, 3)
            chosen.update({(y,n): cells[y,n]['ticker'] for n in range(1,4)})
    return chosen


def pricing(r):
    if r['method'] == 'merger':
        return from_register(r, json.loads(read('late/Action.json')))
    if r['method'] == 'missing':
        assert all(not r[k] for k in ('start','end','percent','precision','cash_factor','tickets'))
        return None
    assert r['ticker'] and r['source'] and F(r['precision']) > 0
    if r['method'] == 'ratio':
        assert not r['percent'] and F(r['start']) > 0
        growth = F(r['end'])/F(r['start'])
    else:
        assert r['method'] == 'percent' and not r['start'] and not r['end']
        growth = 1 + F(r['percent'])/100
    cash = F(r['cash_factor'] or '0')
    count = int(r['tickets'] or 1)
    assert 0 <= cash <= growth and count >= 0
    assert count or growth == cash
    return Position(r['ticker'], growth, cash, count)


def sources():
    chosen = source_checks()
    assets = {}
    for block, years in GROUPS.items():
        rows = table(f'{block}/Outcomes.csv', ('signal_year','rank'))
        assert set(rows) == {(y, n) for y in years for n in range(1,4)}
        for key, row in rows.items():
            assert row['ticker'] == chosen[key], (key, row)
        for y in years:
            assets[y+1] = [pricing(rows[y,n]) for n in range(1,4)]
    market = {}
    for (y,), row in table('Index.csv',('year',)).items():
        assert row['start'] == end_session(y-1).isoformat()
        assert row['end'] == end_session(y).isoformat()
        assert row['source'] and F(row['precision']) > 0
        market[y] = Position('S&P', 1 + F(row['percent'])/100)
    assert set(assets) == set(market) == YEARS
    return chosen, assets, market


def cents(x):
    # Half away from zero using only integer operations.
    doubled = (abs(F(x))*200).__floor__()
    return (1 if x >= 0 else -1)*((doubled + 1)//2)


def match(observed, expected):
    assert set(observed) == set(expected), (set(observed) ^ set(expected))
    count = 0
    for key, fields in expected.items():
        row = observed[key]
        assert set(row) == set(fields)|{'year','bps'}
        for field, wanted in fields.items():
            actual = row[field]
            if wanted is None:
                ok = actual == ''
            elif isinstance(wanted, F):
                ok = bool(actual) and F(actual)*100 == cents(wanted)
            else:
                ok = actual == str(wanted)
            assert ok, (key, field, actual, wanted)
            count += 1
    return count


def expected_tables(assets, market):
    fresh = {}
    carry = {}
    for fee in FEES:
        points = int(10_000*fee)
        rows, history = simulate(assets, market, fee)
        for y, r in rows.items():
            complete = y in history
            fresh[y,points] = dict(known=r['priced'], proceeds=r['known'],
                 needed=F(r['missing_needed']) if not complete else None,
                 three=r.get('end'), omit=r.get('stressed'), omitted=r.get('omit'),
                 index=r['index'], cash=r['cash'], hit=int(r['success']) if complete else None,
                 repeat=int(r['repeat']) if complete and y-1 in history else None)
        for y, r in history.items():
            carry[y,points] = dict(start_year=r['first'], years=y+1-r['first'],
                 three=r['end'], omit=r['stressed'], index=r['index'], cash=r['cash'],
                 target=r['target'], hit=int(r['success']))
    return fresh, carry


def verify():
    assert __debug__ and sys.version_info[:2] == (3,12)
    for receipt in ('InitialLock.json', 'ActionLock.json'):
        for name, code_hash in json.loads(read('independent/'+receipt))['files'].items():
            read('independent/'+name)
            assert FILES['independent/'+name] == code_hash, name
    chosen, assets, market = sources()
    fresh, carry = expected_tables(assets, market)
    checked = {}
    for name, wanted in (('Fresh.csv',fresh), ('Carry.csv',carry)):
        checked[name] = match(table(name,('year','bps')),wanted)
    results = {}
    for fee in FEES:
        rows, history = simulate(assets, market, fee)
        results[str(int(10_000*fee))] = dict(
            complete=list(history), pairs=[y for y in history if y-1 in history],
            successes=[y for y in history if rows[y]['success']],
            repeats=[y for y in history if rows[y]['repeat']],
            losses=[y for y in history if rows[y]['gain'] < 0],
            beats_index=[y for y in history if rows[y]['spread'] > 0],
            worst=min(history, key=lambda y: rows[y]['end'], default=None),
            carry_hits=[y for y in history if history[y]['success']])
        for y, slots in assets.items():
            for slot in slots:
                if isinstance(slot,Merger):
                    ex = slot.exchange(SEED / 3, fee)
                    results[str(int(10_000*fee))]['exchange'] = dict(
                        year=y, delivered=ex.delivered, original_units=float(ex.old_shares),
                        fraction=float(ex.residual), cash=float(ex.cash),
                        fraction_payment=float(ex.fraction_payment), sale=float(ex.sale),
                        sale_fee=float(ex.exit_fee), gross_factor=float(ex.gross/ex.deployed),
                        net_cents=cents(ex.net))
    for script in ('arithmetic.py','verify.py','test_arithmetic.py'):
        read('independent/'+script)
    report = dict(utc=datetime.now(UTC).isoformat(), python=sys.version.split()[0],
                  selected=sum(bool(x) for x in chosen.values()), slots=len(chosen),
                  priced=sum(p is not None for a in assets.values() for p in a),
                  matches=checked, by_bps=results, sha256=FILES)
    print(json.dumps(report, indent=2))
    if '--save' in sys.argv:
        (HERE/'Reconstruction.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    verify()
