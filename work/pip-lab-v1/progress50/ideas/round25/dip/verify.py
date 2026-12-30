"""Metadata, sequential digests, and frozen pick dates only. No market loads or replay."""
import ast
import calendar
import csv
from datetime import datetime, UTC
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sys

assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2] == (3, 12)
HERE = Path(__file__).resolve().parent
P = HERE.parents[2]
LAB = P.parent
S, T, Q = P/'source', P/'transfer', LAB/'teams/quantity_hold'
SYMS = 'BNB BTC ETH SOL TAO XRP ZEC'.split()
checked = {}


def check(path, expected):
    assert path.resolve() == path and path.is_relative_to(LAB) and path.is_file(), path
    key = path.relative_to(LAB).as_posix()
    if key not in checked:
        with path.open('rb') as f:
            checked[key] = hashlib.file_digest(f, 'sha256').hexdigest()
    assert checked[key] == expected, key
    return path


def read(path, expected):
    assert path.stat().st_size < 150000, path
    return json.loads(check(path, expected).read_bytes())


def verify_all(folder, entries):
    for name, h in entries.items():
        check(folder/name, h)


def utc(text):
    return int(datetime.fromisoformat(text).replace(tzinfo=UTC).timestamp())


H = 3600
L, R, U = map(utc, ('2025-08-01', '2026-08-01', '2026-12-01'))
agreement = read(S/'Agreement.json', 'a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3')
receipt = read(S/'Receipt.json', agreement['primary'])
verify_all(S, receipt['files'])
costs = read(S/'Cost-inputs.json', receipt['inputs'])
verify_all(P, costs)
picks = read(S/'Choices.json', costs['source/Choices.json'])
verify_all(S, picks['files'])
inputs = read(S/'Inputs.json', picks['inputs'])
check(S/'Plan.md', inputs['study'])
check(S/'pick.py', inputs['program'])
check(P/'support/Choices.json', inputs['choices'])
assert costs['transfer/Receipt.json'] == inputs['archive']
transfer = read(T/'Receipt.json', inputs['archive'])
seal = read(T/'Sealed.json', transfer['sealed'])
verify_all(T, seal['code'])
verify_all(LAB, seal['pinned'])
assert seal['clock']['shared_a'] == seal['clock']['shared_b'] == [L, U]
freeze = read(P/'Freeze.json', seal['pinned']['progress50/Freeze.json'])
verify_all(P, freeze['shared'])
verify_all(LAB, freeze['sources'])
assert len(inputs['rules']) == 8
for rule, h in inputs['rules'].items():
    assert freeze['rules'][rule] == h
    check(P/rule/'rule.py', h)

# Trace both the lot definitions and the price certificates without importing simulators.
q = read(Q/'Receipt.json', '03eba4e1876656982c9d6ef1336c747e29bea9b422178a260b3152fc6f029015')
source = read(Q/'Source.json', q['source'])
method = read(Q/'Seal.json', q['seal'])
assert source['method'] == q['seal']
snapshot = read(Q/'Freeze.json', method['freeze'])
margin = LAB/'runs/brief29/margin/check.py'
pins, = [ast.literal_eval(n.value) for n in ast.parse(margin.read_bytes()).body
         if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
         and n.targets[0].id == 'pins']
verify_all(LAB, pins)
assert pins['teams/quantity_hold/Source.json'] == q['source']
rules = read(Q/'Rules.json', q['outputs']['Rules.json'])
assert sorted(rules) == SYMS
books = []
for label in ['rules', 'quotes']:
    key = 'teams/spot_fit_213/kucoin_' + label + '.json'
    doc = read(LAB/key, snapshot['inputs'][key])
    assert doc['status'] == 200 and len(doc['items']) == 7
    books.append({r['symbol']: r for r in doc['items']})
fields = dict(minimum='baseMinSize', maximum='baseMaxSize', step='baseIncrement',
              tick='priceIncrement', quote_min='quoteMinSize', quote_max='quoteMaxSize',
              min_funds='minFunds', quote_step='quoteIncrement')
for s in SYMS:
    r, fees = [book[s+'-USDT'] for book in books]
    assert r['enableTrading'] and r['quoteCurrency'] == r['feeCurrency'] == 'USDT'
    assert Decimal(r['takerFeeCoefficient']) == Decimal(fees['takerCoefficient']) == 1
    assert Decimal(fees['takerFeeRate']) == Decimal('0.001')
    assert set(fields) == set(rules[s])
    assert all(Decimal(r[val]) == Decimal(rules[s][key]) > 0 for key, val in fields.items())

# Count only already attested complete hours. Never infer row coverage from file size alone.
ku = read(Q/'Coverage.json', q['outputs']['Coverage.json'])
venue = LAB/'venue_public'
manifest = read(venue/'Manifest.json', source['manifest'])
assert not source['stopped'] and not manifest['stopped']
assert manifest['calls'] == len(source['pages']) == 63
assert ku['archive'] == [L-168*H, utc('2026-12-28')]
assert source['sha256'] == transfer['sources']
for s in SYMS:
    assert source['missing'][s] == manifest['missing'][s] == 0
    assert manifest['files'][s+'.csv'] == source['sha256'][s]
    check(venue/(s+'.csv'), source['sha256'][s])
    rows = ku['series'][s]
    assert rows['valid'] == rows['rows'] == 12504 and not rows['invalid'] and not rows['missing']
    for i in range(9):
        assert source['pages'][f'{s}-{i}.json'] == ['ok', 1440 if i < 8 else 984]

b = transfer['extra_archive']
meta = read(LAB/'inputs/majors.json', seal['pinned']['inputs/majors.json'])
assert meta['symbols'] == b['symbols'] == [s+'USDT' for s in SYMS]
assert meta['sha'] == seal['pinned']['inputs/majors.bin']
assert meta['start'] == b['first'] <= L - 168*H
assert meta['start'] + H*meta['hours'] == meta['end'] == R
assert meta['hours']*7 == b['original_bars']
assert b['missing_bars'] == 0 and b['end_exclusive'] == U
later = LAB/'later_archive'
months = read(later/'Manifest.json', seal['pinned']['later_archive/Manifest.json'])
assert months['complete'] and len(months['sources']) == b['checked_later_pairs'] == 28
records = {(row['symbol'], row['month']): row for row in months['sources']}
for s in SYMS:
    for month in range(8, 12):
        name = f'{s}USDT-1h-2026-{month:02}.zip'
        record = records[s+'USDT', f'2026-{month:02}']
        assert record['file'] == name and record['sha256'] == b['zip'][name]
        assert record['hours'] == record['bars'] == 24*calendar.monthrange(2026, month)[1]
        assert record['inactive'] == record['missing'] == 0
        check(later/name, record['sha256'])
        side = check(later/(name+'.CHECKSUM'), record['checksum_sha256'])
        assert side.read_text('ascii').split() == [record['sha256'], name]
assert b['later_bars'] == months['hours'] == (U-R)//H*7

counts = {}
for name, start, expected in [('full', L, 1948), ('restart', R, 488)]:
    assert start - 168*H == utc(str(datetime.fromtimestamp(start, UTC).year)+'-07-25')
    assert start >= ku['archive'][0]+168*H and U <= ku['archive'][1]
    assert start >= b['first']+168*H and U <= b['end_exclusive']
    assert picks['overlap'][name]['dates'] == (U-start)//(6*H) == expected
    counts[name] = dict(reviews=expected, prior_hours=168, hours_per_symbol=(U-start)//H+168,
                        hours_per_feed=7*((U-start)//H+168), warmup_utc=start-168*H)
for file in ['Picks.csv', 'Options.csv']:
    with (S/file).open('r', encoding='ascii', newline='') as f:
        for stamp, row in zip(range(L, U, 6*H), csv.DictReader(f, strict=True), strict=True):
            assert row.pop('decision') == datetime.fromtimestamp(stamp, UTC).strftime('%Y-%m-%dT%H:%MZ')
            assert all(sym in ['', *SYMS] for sym in row.values())
print(json.dumps(dict(scope='Pinned coverage metadata, digest checks and review clocks only',
                      windows=counts, rules=7, kucoin_files=7, binance_zip_pairs=28,
                      hashes=len(checked), sha256=checked), sort_keys=True, indent=2))
