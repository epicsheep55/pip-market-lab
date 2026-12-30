"""PIP-130, source audit. Run using project Python 3.12 with -B -I -S."""
from pathlib import Path
from datetime import date
import csv, hashlib, json, math, sys
from decimal import Decimal as D

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[2]
MULTI = LAB / 'multi_asset'
REG = LAB / 'teams/december_three/Register.csv'
PARQUET = MULTI / 'Daily.parquet'
DATES = MULTI / 'Adjusted.csv'

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

assert sys.version_info[:2] == (3, 12)
assert sha(PARQUET) == '89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b'
assert sha(REG) == 'e05e7fd2db290323ebe5047ee4b8cd30b9635c035f0b2164f7517732cd4797ea'
assert sha(DATES) == '09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
sys.path.insert(0, str(MULTI / 'vendor'))
import duckdb

def records(path):
    with path.open('r', encoding='utf8', newline='') as f:
        yield from csv.DictReader(f)

def local_coverage():
    wanted = [r for r in records(REG) if int(r['rank']) <= 3]
    assert len(wanted) == len({(r['year'],r['ticker']) for r in wanted}) == 30
    sessions = [r['Date'] for r in records(DATES)]
    db = duckdb.connect(':memory:')
    columns = {r[0] for r in db.execute('describe select * from read_parquet(?)',[str(PARQUET)]).fetchall()}
    by_year = {}
    for r in wanted:
        a,b,sym = r['start'],r['end'],r['ticker']
        assert r['published'] < a < b and sym.isalpha()
        expected = [d for d in sessions if a <= d <= b]
        months = {d[:7]: d for d in expected}
        assert len(months) == 13 and min(months.values()) == a and max(months.values()) == b
        year = by_year.setdefault(r['year'],dict(session_count=len(expected),available=[],absent=[]))
        if sym not in columns:
            year['absent'].append(sym)
            continue
        values = db.execute(
            f'SELECT CAST("Date" AS DATE), "{sym}" FROM read_parquet(?) WHERE "Date" BETWEEN ? AND ? ORDER BY 1',
            [str(PARQUET),date.fromisoformat(a),date.fromisoformat(b)]).fetchall()
        assert [d.isoformat() for d,_ in values] == expected
        assert all(v is not None and math.isfinite(v) and v>0 for _,v in values)
        year['available'].append(sym)
    db.close()
    assert sum(len(y['available']) for y in by_year.values()) == 12
    assert [y for y,s in by_year.items() if not s['absent']] == ['2024']
    return by_year

def mro_check():
    # Source.md gives the primary evidence behind the prices and distributions.
    start, end = D('16.42'), D('27.07')
    high = list(map(D,['26.04','32.17','27.36','33.03']))
    dividends = list(map(D,['0.07','0.08','0.08','0.09']))
    assert sum(dividends) == D('0.32')
    pct = lambda ratio: (ratio-1)*100
    limit = pct(D('200.5')/D('120.5')) + D('0.25')
    worst = pct(end/start*math.prod(1+d/p for d,p in zip(dividends,high,strict=True)))
    cash = pct((end+sum(dividends))/start)
    assert limit < worst < cash
    return {'proxy_pct_plus_rounding_and_tolerance': str(limit),
            'lower_bound_gross_pct_reinvest_at_quarter_high': str(worst),
            'gross_pct_cash_dividends': str(cash)}

if __name__ == '__main__':
    report = {'date_utc':'2026-12-29','purpose':'Independent source and convention checks only',
              'hashes':{p.name:sha(p) for p in [REG, PARQUET, DATES, Path(__file__)]},
              'calendar':local_coverage(),'MRO_2022':mro_check()}
    result = json.dumps(report, indent=2) + '\n'
    dest = ROOT / 'Source.json'
    if dest.exists():
        assert dest.read_text(encoding='utf8') == result
    else:
        dest.write_text(result,encoding='utf8',newline='\n')
    print('Source checks passed. 12 of 30 issuer-years in the adjusted archive. MRO conflict confirmed.')
