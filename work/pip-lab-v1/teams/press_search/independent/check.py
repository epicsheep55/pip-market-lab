"""Read-only verification of the two press searches. Python 3.12, no web access."""
import csv
from datetime import date, datetime, timedelta
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = ROOT.parent / 'published_leaders'
YEARS = {2015: ('early', '2015-12-31', '2016-12-30'),
         2022: ('recent', '2022-12-30', '2023-12-29')}
SEALED = {2015: 'a69f5f5e0de3ec6ba261466ed6346a1859a762d5637113e5788af77aaab1bfc5',
          2022: 'e96de747795173835563781470af611bbbc574610c2d148385f5afb36256c61e'}
SEL = 'signal_year,rank,ticker,issuer,published,as_of,basis,search_pass,url,note'.split(',')
OUT = 'signal_year,rank,ticker,method,start,end,percent,precision,source,note'.split(',')

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def record(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def rows(path, fields=None):
    with path.open(encoding='utf-8-sig', newline='') as file:
        reader = csv.DictReader(file)
        if fields:
            assert reader.fieldnames == fields, path
        data = list(reader)
    assert all(None not in r and None not in r.values() for r in data)
    return data

def utc(meta):
    stamp = datetime.fromisoformat(meta['utc'])
    assert stamp.utcoffset() == timedelta(0)
    return stamp

def timely(year, publication, observed):
    pub = date.fromisoformat(publication)
    asof = date.fromisoformat(observed or publication)
    return (date(year, 12, 1) <= asof <= pub <= date(year, 12, 29)
            and pub < date.fromisoformat(YEARS[year][1]))

def coverage(s, o):
    assert len(s) == len(o) == 5
    assert sum(bool(name) for name in s) in (0, 5)
    assert all(not priced or name for name, priced in zip(s, o))
    return 'complete' if all(o) else ('incomplete' if all(s) else 'unselected')

def challenge():
    for y in YEARS:
        assert timely(y, f'{y}-12-01', '') and timely(y, f'{y}-12-29', f'{y}-12-28')
        assert not timely(y, f'{y}-12-30', f'{y}-12-29')
        assert not timely(y, f'{y}-12-20', f'{y}-11-30')
        assert not timely(y, f'{y}-12-10', f'{y}-12-11')
    assert coverage([1]*5, [1]*4+[0]) == 'incomplete'
    assert coverage([0]*5, [0]*5) == 'unselected'
    for names, prices in (([1,1,1,0,0], [0]*5), ([0]*5, [1]*5)):
        try:
            coverage(names, prices)
        except AssertionError:
            continue
        raise AssertionError('Partial selection or return assigned to an absent selection')

def searches():
    templates = re.findall(r'^\d\. `([^`]+)`', (ROOT/'Plan.md').read_text(encoding='utf-8'), re.M)
    assert len(templates) == 5
    links = []
    for year, passes in ((2015, [1,2,3,4,5]),(2022,[2,3,5])):
        folder = ROOT/f'dec{year%100}'
        report = (folder/'README.md').read_text(encoding='utf-8')
        ledger, attempts = [], []
        if year == 2015:
            raw = record(folder/'Search.json')
            for block in raw:
                for item in block['ordered_results']:
                    ledger.append((block['pass'], item['position'], item['url']))
                    match = re.match(r'^(\d+) ·', item.get('check',''))
                    if match:
                        attempts.append((int(match.group(1)), ledger[-1]))
        else:
            for item in rows(folder/'Results.csv'):
                ledger.append((int(item['pass']), int(item['result_position']), item['url']))
                if item['candidate_open']:
                    attempts.append((int(item['candidate_open']),ledger[-1]))
            seal = record(folder/'SelectionLock.json')
            assert seal['searched_passes']==passes and seal['skipped_passes']==[1,4]
        counts = []
        assert list(dict.fromkeys(p for p, *_ in ledger)) == passes
        for p in passes:
            query = templates[p-1].replace('"A"', '"Netflix"').replace('"B"', '"Amazon"')
            query = query.replace(' Y', f' {year}') + f' after:{year}-11-30 before:{year}-12-30'
            assert query in report
            if year == 2015:
                assert raw[p-1]['query'] == query
            positions = [index for trial, index, _ in ledger if trial == p]
            assert 1 <= len(positions) <= 15 and positions == list(range(1,len(positions)+1))
            counts.append(len(positions))
        assert counts == ([13,12,14,15,5] if year==2015 else [10,15,9])
        assert [n for n, _ in attempts] == list(range(1,9)) and attempts[-1][1]==ledger[-1]
        assert len({entry[2] for _, entry in attempts}) == len(attempts)
        print(year, 'passes',passes,'positions',counts,'total',len(ledger),'candidate attempts',len(attempts))
        links.extend(url for _, _, url in ledger)
    print('Combined result positions',len(links),'distinct literal URLs',len(set(links)))

def main():
    if not __debug__ or sys.version_info[:2] != (3,12):
        raise SystemExit('Use Python 3.12 without optimization')
    challenge()
    freeze = record(ROOT/'Freeze.json')
    assert freeze['sha256'] == digest(ROOT/'Plan.md')
    assert freeze['prior_plan'] == digest(ORIGINAL/'Plan.md')
    assert freeze['hurdle_plan'] == digest(ROOT.parents[1]/'leader_hurdle'/'Plan.md')
    history = record(ORIGINAL/'Receipt.json')
    for kind in ('input_sha256','output_sha256'):
        for name, sha in history[kind].items():
            assert digest(ORIGINAL / name) == sha, name
    old = rows(ORIGINAL/'Register.csv')
    assert len(old) == 50
    assert {int(r['signal_year']) for r in old if r['method']=='missing'} == set(YEARS)
    for report in ('Fresh.csv','Carry.csv'):
        table = rows(ORIGINAL/report)
        assert len(table) == 20
        for row in table:
            year = int(row['year'])
            if year-1 in YEARS:
                assert row['priced']=='0' and not any(row[x] for x in ('basket','without_best','hit','open','annual_gain'))
            elif year-2 in YEARS:
                assert int(row['span_begin']) == year and float(row['open']) == 40000.0
    print('Original press study hashes verified. All three plan hashes verified.')
    print('Synthetic date, coverage and absent-selection tests passed.')
    if sys.argv[1:] == ['--baseline']:
        return
    searches()
    for year, (block, enter, leave) in YEARS.items():
        old_gap = [r for r in old if int(r['signal_year']) == year]
        assert len(old_gap) == 5 and all(not r['ticker'] and not r['pct']
            and r['entry'] == enter and r['exit'] == leave for r in old_gap)
        folder = ROOT/f'dec{year%100}'
        seal = record(folder/'SelectionLock.json')
        assert digest(folder/'Selections.csv') == seal['sha256'].lower() == SEALED[year]
        assert utc(record(ORIGINAL/block/'SelectionLock.json')) < utc(freeze) < utc(seal)
        names = rows(folder/'Selections.csv', SEL)
        prices = rows(folder/'Outcomes.csv', OUT)
        state = coverage([r['ticker'] for r in names], [p['method']!='missing' for p in prices])
        assert state == 'unselected'
        assert len({r['url'] for r in names}) == len({r['published'] for r in names}) == 1
        for rank, (r, p) in enumerate(zip(names, prices), 1):
            assert r['signal_year'] == p['signal_year'] == str(year)
            assert r['rank'] == p['rank'] == str(rank)
            assert r['ticker'] == p['ticker']
            if state == 'unselected':
                assert not any(r[k] for k in SEL[2:-1]) and r['note']
            else:
                assert timely(year,r['published'],r['as_of']) and r['issuer'] and r['basis']
                assert r['url'].startswith(('https://','http://')) and 1 <= int(r['search_pass']) <= 5
            if p['method'] == 'missing':
                assert not any(p[k] for k in ('percent','precision','start','end')) and p['note']
            else:
                assert p['source'] and p['precision'] and p['method'] in ('annual','ratio','graph')
        print(year, state, 'priced', sum(r['method'] != 'missing' for r in prices),
              'locked',seal['utc'], 'selection',seal['sha256'], 'outcomes',digest(folder/'Outcomes.csv'))

if __name__ == '__main__':
    main()
