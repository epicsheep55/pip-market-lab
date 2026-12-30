"""Replay both PIP-440 diagonal accounts with the exact previously recorded tickets."""
from decimal import Decimal as D
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
i = runpy.run_path(str(HERE / 'inputs.py'))
INVENTORY = '4f910382c496caa1c0d597c2955514cd025fab527a6c1f4571380548c83f8f4d'
INVENTORY_REPORT = '62fdc295d24233f72ae12b99ba7b3dd48fa223bd7b3ce7820564230adf3f43fb'
OLD, read = i['OLD'], i['read']


def original(e):
    path = HERE / 'residual/inventory.py'
    i['check'](path, INVENTORY)
    i['check'](HERE / 'residual/Inventory.json', INVENTORY_REPORT)
    index = runpy.run_path(str(path))['inventory']()
    cache = {}
    for (feed, micro, decision, symbol, cap, hours), r in index.items():
        key = feed, int(micro), e['epoch'](decision), symbol, cap, hours
        assert key not in cache and r['status'] in ('close','open','ok')
        sale = None
        if r['status'] == 'ok':
            sale = {k: r[k] if k in ('entry','exit','reason') else D(r[k]) for k in e['SOLD']}
        cache[key] = (r['status'], sale, None)
    assert len(cache) == 1232
    return cache


class Replay:
    # Fail closed on an unfamiliar term. This replay does no pricing.
    def __init__(self, cache):
        self.cache = cache
        self.seen = set()
        self.requests = 0

    def lookup(self, info, d, cap, hold):
        key = info['feed'], info['micro'], d, info['symbol'], cap, hold
        status, sale, error = self.cache[key]
        assert error is None
        self.requests += 1
        used = 'shared_day' if key in self.seen else 'computed'
        self.seen.add(key)
        return status, sale, used


def equal(rows, path):
    n = 0
    for a, b in zip(rows,read(path),strict=True):
        assert a.keys()==b.keys()
        for k,v in a.items():
            assert (v == D(b[k]) if isinstance(v,D) else str(v)==b[k]), (path,k,v,b[k])
        n += 1
    return n


def control(account):
    return D(account['control']), D(account['passive'])


def replay(e, starts, end, seq):
    cache = original(e)
    prices = Replay(cache)
    rows = {'Accounts': [], 'Sales': [], 'Reviews': []}
    cases = {}
    for r in read(OLD / 'Accounts.csv'):
        w, f, m = r['window'], r['feed'], int(r['micro'])
        key = w, f, m
        assert key not in cases
        result = e['account'](starts[w], end, key, seq[f], control(r), prices)
        account, sales, reviews, issue = result
        assert not issue
        cases[key] = (account, sales, reviews)
        rows['Accounts'].append(account)
        rows['Sales'].extend(sales)
        rows['Reviews'].extend(reviews)
    assert prices.seen == cache.keys() and prices.requests == 1604
    matched = {name:equal(values, OLD/(name+'.csv')) for name,values in rows.items()}
    assert matched == dict(Accounts=8, Sales=564, Reviews=9744)
    report = dict(study='PIP-464', freeze=i['FROZEN'], release=i['RELEASE'],
                  novelty=i['NOVEL'], inventory=INVENTORY_REPORT, exact=matched, repriced=0,
                  appointments=prices.requests, distinct=len(cache), missing=0, unresolved=0)
    return report, cases, cache


if __name__ == '__main__':
    assert sys.argv[1:] in ([],['create'])
    result, _, _ = replay(*i['init']())
    print(i['proof']('Diagonals.json',i['pack'](result),len(sys.argv)==2),result['exact'])
