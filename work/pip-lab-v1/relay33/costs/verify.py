"""PIP-450. Read only archived PIP-440 accounts and an independent settled ledger."""
import csv
from decimal import Decimal, localcontext
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1]/'relay128/ideas'
PIN = '9bddd56f5e683317c2ffa940a168661cac9bae0c13c821f2c3a12a880089f974'
WINDOWS = ('full','restart')
TERMS = ('gross','cost','cash','commissions','drag','fixed')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def value(x):
    with localcontext(prec=60):
        n = F(x)
        d = Decimal(n.numerator)/Decimal(n.denominator)
        assert F(d)==n
        return d


def cents(x):
    return format(value(F(x)*100),'f')


def pct(part,total):
    return None if not total else format(100*value(part)/value(total),'.4f')


def pins():
    assert digest(PRIOR/'Result.json')==PIN
    result = json.loads((PRIOR/'Result.json').read_bytes())
    assert digest(PRIOR/'Agreement.json')==result['agreement']
    agree = json.loads((PRIOR/'Agreement.json').read_bytes())
    for doc in [result,agree]:
        assert doc['study']=='PIP-440' and doc['accepted_for_live_use'] is False
        assert doc['missing']==doc['unresolved']==doc['new_market_evidence']==0
        assert doc['verified']['Accounts']==8 and doc['verified']['Sales']==564
    files = {'Accounts.csv':agree['files']['Accounts.csv'],'critic/Sales.csv':agree['critic']['Sales.csv']}
    assert all(digest(PRIOR/k)==result['files'][k]==v for k,v in files.items())
    return dict(files,**{'Result.json':PIN,'Agreement.json':result['agreement']})


def ledger_match(ledger):
    seen = set()
    with (PRIOR/'Accounts.csv').open(encoding='utf-8-sig',newline='') as source:
        for r in csv.DictReader(source,strict=True):
            k = (r['window'],r['feed'],int(r['micro']))
            assert k not in seen and k in ledger
            seen.add(k)
            a = ledger[k]
            assert a['sales']==int(r['sales'])
            assert all(a[n]==F(r[n]) for n in ('gross','cost','cash'))
            assert a['cash']==8+a['gross']-a['cost']
            assert a['cost']==a['drag']+a['commissions']+a['fixed']
            assert a['fixed']==F(2*k[2]*a['sales'],10**6)
    assert seen==ledger.keys()==set(product(WINDOWS,('kucoin','binance'),(0,200)))
    assert sum(a['sales'] for a in ledger.values())==564


def compare(gaps,ledger):
    assert gaps.keys()==set(product(WINDOWS,(0,200)))
    records,changes = [],[]
    for window in WINDOWS:
        cases = []
        for fee in (0,200):
            k,b = [ledger[window,feed,fee] for feed in ('kucoin','binance')]
            d = {term:k[term]-b[term] for term in TERMS}
            cases.append(d)
            reference = gaps[window,fee]
            assert all(reference[n]==d[n] for n in ('gross','cost','cash'))
            excess = k['sales']-b['sales']
            assert reference['sales']==excess
            assert d['gross']-d['cost']==d['cash']
            assert d['cost']==d['drag']+d['commissions']+d['fixed']
            assert d['fixed']==F(excess*2*fee,10**6)
            records.append(dict(window=window,micro=fee,excess_sales=excess,
                       cost_share_of_gross_pct=pct(d['cost'],d['gross']),
                       **{name:cents(n) for name,n in d.items()}))
        delta = {n:cases[1][n]-cases[0][n] for n in TERMS}
        rest = delta['gross']-delta['commissions']-delta['drag']
        assert delta['cash']==rest-delta['fixed']
        changes.append(dict(window=window,change_beyond_fixed=cents(rest),
                            **{n:cents(v) for n,v in delta.items()}))
    return records,changes


def build():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode
            and sys.flags.no_site and sys.flags.isolated and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S with no arguments')
    inputs = pins()
    owners = json.loads((HERE/'Owners.json').read_bytes())
    assert len(owners)==len({o['file'] for o in owners})==3
    assert {o['id'] for o in owners}=={'costs','reversal','critic'}
    methods = {k:digest(HERE/k) for k in ['Owners.json','Plan.md',*(o['file'] for o in owners)]}
    accounts,proof = [run_path(str(HERE/n)) for n in ['reversal/gaps.py','critic/audit.py']]
    checks = dict(reversal=accounts['tests'](),critic=proof['tests']())
    assert all(type(v) is int and v>0 for v in checks.values())
    gaps = accounts['gaps'](PRIOR/'Accounts.csv')
    ledger = proof['audit'](PRIOR/'critic/Sales.csv')
    ledger_match(ledger)
    records,changes = compare(gaps,ledger)
    report = dict(id='PIP-450',source='PIP-440',units='cents except counts, micro per leg and percent',
                  direction='KuCoin minus Binance on the original settled histories',
                  fee_change='200 minus zero on each difference. change_beyond_fixed = change in cash + change in fixed cost.',
                  gross='Recorded gross movement, before adverse pricing and tick rounding, commissions and fixed charges',
                  inputs=inputs,methods=methods,checks=checks,accounts=8,sales=564,
                  pairs=records,changes=changes,missing=0,unresolved=0,fresh_sales=0,live_authority=False)
    return (json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


if __name__=='__main__':
    data = build()
    assert (HERE/'Result.json').read_bytes()==data
    print('PIP-450 verified. Four differences matched eight accounts and 564 settled rows.',
          'Result SHA-256',sha256(data).hexdigest())
