"""Offline checks of the archived full-period winner subtractions."""
import csv
import json
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
SOURCE = "progress50/ideas/round61/Durations.csv"
LEDGERS = {24: "progress50/ideas/round47/Sales.csv",
           48: "progress50/ideas/round61/Sales.csv",
           72: "progress50/ideas/round59/Sales.csv"}

def read(name):
    with (LAB / name).open(encoding='utf-8-sig', newline='') as stream:
        return [row for row in csv.DictReader(stream) if row['window']=='full']

def build():
    by_key = defaultdict(list)
    for hours, name in LEDGERS.items():
        for row in read(name):
            by_key[hours, row['feed'], int(row['micro'])].append(row)
    cases = []
    expected = {(h, f, m) for h in LEDGERS for f in ('kucoin', 'binance') for m in (0,200)}
    assert set(by_key) == expected
    for source in read(SOURCE):
        hours, feed, micro = key = int(source['hours']), source['feed'], int(source['micro'])
        rows = by_key.pop(key)
        assert len(rows) == int(source['sales'])
        pnl = defaultdict(D)
        net = []
        cash = D(8)
        prior = '2025-08-01T00:00Z'
        for row in rows:
            assert prior <= row['entry'] <= row['exit'] < '2026-12-01T00:00Z'
            prior = row['exit']
            assert D(0) < D(row['debit']) <= min(D('.62'),cash/10)
            gain = D(row['credit']) - D(row['debit'])
            assert gain == D(row['net'])
            cash += gain
            assert cash == D(row['settled'])
            pnl[row['symbol']] += gain
            net.append(gain)
        winner = max(pnl, key=pnl.get)
        best = max(net)
        assert best > 0 and pnl[winner] > 0
        assert source['top'] == winner == 'ZEC'
        assert sum(r['symbol']==winner for r in rows) == int(source['zec_count'])
        assert any(r['symbol']==winner and g<0 for r,g in zip(rows,net))
        assert D(source['net']) == cash-8 and D(source['cash']) == cash
        assert D(source['best']) == best and D(source['no_best']) == cash-best
        assert D(source['zec_net']) == D(source['top_net']) == pnl[winner]
        assert D(source['no_asset']) == D(source['no_zec']) == cash-pnl[winner]
        assert D(source['no_asset']) == 8+sum(g for r,g in zip(rows,net) if r['symbol']!=winner)
        assert int(source['passed'])==0
        cases.append(dict(feed=feed, hours=hours, micro=micro, sales=len(rows), cash=str(cash),
                          best_sale_asset=rows[net.index(best)]['symbol'], best_sale_net=str(best),
                          no_best=str(cash-best), top=winner, top_sales=int(source['zec_count']),
                          top_net=str(pnl[winner]), no_asset=str(cash-pnl[winner])))
    assert not by_key
    assert all(D(c['cash']) > 8 and D(c['no_best']) > 8 for c in cases)
    assert {(c['feed'], c['hours'], c['micro']) for c in cases if D(c['no_asset']) > 8} == {
        (f,h,m) for f,h in [('binance',24),('kucoin',72)] for m in (0,200)}
    assert all(D(c['no_asset']) != 8 for c in cases)
    return dict(source=SOURCE, ledgers=list(LEDGERS.values()), window='full',
                start_utc='2025-08-01', end_exclusive_utc='2026-12-01',
                units='USD, except micro which counts extra millionths of USD per side',
                start_cash='8', above_start=dict(original=12, no_best=12, no_asset=4),
                method='Subtract the single best after-cost gain or separately all net results for the best coin. Keep the remaining trades and sizes fixed.',
                limitation='Historical concentration only. No replacement trades or rescaling, independent forward sales, or trade authority.',
                cases=cases)

if __name__ == '__main__':
    check = build()
    assert check == json.loads((HERE / 'Wins.json').read_text(encoding='utf-8'))
    print('Verified 12 full-period cases and',sum(c['sales'] for c in check['cases']),'ledger rows.')
