"""Offline chronology, gap, cash and calculation checks using Python 3.12."""
from replay import *
from lock import sha
import sys

checks = []


def test(label, value):
    if not value:
        raise AssertionError(label)
    checks.append(label)


def rejected(label, callback):
    try:
        callback()
    except ValueError:
        checks.append(label)
    else:
        raise AssertionError(label)


def synthetic():
    stocks = [dict(ticker=t, method='percent', percent=p, precision='0.01', rank=str(r))
              for r, (t, p) in enumerate([('B','150'), ('C','170'), ('A','170')], 1)]
    dated = [dict(r, published='2006-12-28', as_of='2006-12-27', basis='YTD', url='https://example.org',
                  issuer=r['ticker'], search_pass='1') for r in stocks]
    validate_selection(dated, 2006)
    for label, key, value in [('last session', 'published', '2006-12-29'),
                              ('late publication', 'published', '2006-12-30'),
                              ('November measurement','as_of','2006-11-30')]:
        rejected(label, lambda: validate_selection([dict(r,**{key:value}) for r in dated], 2006))
    rejected('mixed articles', lambda: validate_selection(dated[:2]+[dict(dated[-1],url='https://example.net')], 2006))
    rejected('partial roster', lambda: validate_selection(dated[:2], 2006))
    rejected('duplicate symbol', lambda: validate_selection(dated[:2]+[dict(dated[-1],ticker='B')], 2006))
    empty = dict(stocks[0],method='missing',percent='',precision='')
    annual = {year: stocks if year != 2011 else [empty, *stocks[1:]] for year in range(2009, 2013)}
    bench = {y: dict(method='percent', percent='5',precision='0.01') for y in annual}
    for bp in (5,20):
        tag = f'at {bp}bp'
        data = calculate(annual, bench, {}, bp)
        f = data['Fresh']
        c = data['Carry']
        test('adjacent repeat only '+tag, [r[11] for r in f] == ['',1,'',''])
        test('gap resets all paths '+tag, [r[2] for r in c] == [2009,2009,2012] and c[0][4:8] == c[2][4:8])
        test('gap subtotal and withheld stress '+tag, f[2][2] == 2 and D(f[2][3]) > 0 and f[2][5:8] == ['','',''])
        test('residual target '+tag, D(f[2][3])+D(f[2][4]) == GOAL)
        test('equal weight and alphabetical tie '+tag, f[0][7] == 'A' and D(f[0][6]) < D(f[0][5]))
        test('no fill on $8 '+tag, all(position(D(8)/3,bp,r,{}).invested == D(0) for r in stocks))
        rate = D(bp)/10000
        test('minimum is inclusive '+tag, position(26+25*rate,bp,stocks[0],{}).invested == 25)
        flat = position(101+100*rate,bp,dict(stocks[0],percent='0'),{})
        test('flat return pays both charges '+tag, flat.capital-flat.net == 2+200*rate)
        cash = position(101+100*rate,bp,dict(stocks[0],percent='10',cash_factor='1.1',tickets='0'),{})
        test('forced cash no sale fee '+tag, cash.net == 110 and cash.fee_out == 0)
        test('unpriced stays missing '+tag, position(SEED,bp,empty,{}) is None)


def evidence():
    test('Python 3.12', sys.version_info[:2] == (3,12))
    stamps = [check(name) for name in ('Freeze.json','Membership.json','ActionLock.json','ScoreLock.json')]
    test('code and selection lock ordering', stamps == sorted(stamps))
    groups, market, terms = load()
    test('all ten years', sorted(groups) == list(range(2006,2016)) and sum(map(len, groups.values())) == 30)
    test('three slots named', sum(1 for g in groups.values() for r in g if r['ticker']) == 3)
    for group in GROUPS:
        r = read(group+'/SelectionLock.json')
        test(group+' selection hash', sha(group+'/Selections.csv') == r['sha256'])
        test(group+' search hash', sha(group+'/Search.md') == r['search_sha256'])
    for bp in (5,20):
        tag = f'at {bp}bp'
        reconstructed = calculate(groups,market,terms,bp)
        for name,items in reconstructed.items():
            actual = [list(r.values()) for r in rows(name+'.csv') if int(r['bps'])==bp]
            test(name+' reproduces '+tag, actual == [[str(v) for v in item] for item in items])
        actual = next(r for r in reconstructed['Fresh'] if r[0]==2013)
        bounds = next(r for r in reconstructed['Bounds'] if r[0]==2013)
        test('robust index advantage, not goal '+tag, D(bounds[2]) > D(bounds[7]) and D(bounds[3]) < GOAL)
        test('omission reverses advantage '+tag, D(bounds[5]) < D(bounds[6]) and bounds[8]==1)
        test('index gain below annual goal '+tag, all(D(r[8])<GOAL for r in reconstructed['Fresh']))
        test('no links across absent years '+tag, len(reconstructed['Carry'])==1 and all(r[11]=='' for r in reconstructed['Fresh']))
        test('missing publication sensitivity '+tag, all(r[-1]==0 for r in reconstructed['Bounds']))
        sold = position(SEED/3,bp,groups[2013][1],terms)
        test('whole shares only '+tag, sold.gross_sale % D('10.75')==0)
        test('exclude cash from fees '+tag, sold.fee_out == 1+sold.gross_sale*bp/10000)
        test('greatest omission '+tag, actual[7]=='WHR')
        test('merger proceeds below proportional approximation '+tag, sold.net < position(SEED/3,bp,groups[2013][1],terms,continuous=True).net)
        test('unpriced aggregate withheld '+tag, all(r[2:8]==[0,'0.00','88000.00','','',''] for r in reconstructed['Fresh'] if r[0]!=2013))


if __name__ == '__main__':
    synthetic()
    evidence()
    report = {'python':sys.version.split()[0], 'passed':len(checks),'checks':checks}
    (ROOT / 'Tests.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8', newline='\n')
    print(report['passed'], 'checks passed')
