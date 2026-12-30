"""PIP-442 independent challenge. Read only closed sales and the original scorecard."""
import csv
import hashlib
import io
from collections import defaultdict
from decimal import Decimal as D
from itertools import product
from pathlib import Path


IDEAS = Path(__file__).resolve().parents[3] / 'progress50' / 'ideas'
SOURCES = {
    24: (47, '6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7'),
    48: (61, 'fa94f2bb44895c41ae89214f1019a759713cdbb3e629c1076462967cc55fd170'),
    72: (59, '09368bb6daf5d03ebb0f779c7e8d3ee480077dc820f68fd3faca53bb04d3c19f'),
}
SCORE = '4fcbdc93608c1e1350706c4471392641f21f0c39c19f6c29f2a33081f2d87fbc'


def require(test, detail):
    if not test:
        raise ValueError(detail)


def read(number, filename, expected):
    path = IDEAS / f'round{number}' / filename
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == expected, path)
    return csv.DictReader(io.StringIO(data.decode('utf-8-sig')))


def key(hours, row):
    return hours, row['window'], row['feed'], int(row['micro'])


def fee_free(row):
    # Actual recorded units and adjusted prices. Only per-side charges disappear.
    return D(row['units']) * (D(row['sell']) - D(row['buy']))


def gross(rows):
    return 8 + sum(D(row['gross']) for row in rows)


def main():
    groups = defaultdict(list)
    for hours, (number, digest) in SOURCES.items():
        for sale in read(number, 'Sales.csv', digest):
            k = key(hours, sale)
            groups[k].append(sale)
    score = {}
    for row in read(61, 'Durations.csv', SCORE):
        k = key(int(row['hours']), row)
        require(k not in score, k)
        score[k] = row
    expected = set(product(SOURCES, ('full', 'restart'), ('kucoin', 'binance'), (0, 200)))
    require(set(groups) == set(score) == expected, 'grid mismatch')
    under = {}
    for k, sales in groups.items():
        hours, window, feed, micro = k
        charge = D(micro) / 1_000_000
        last = ''
        cash = D(8)
        for row in sales:
            require(last < row['decision'] < row['entry'] <= row['exit'], k)
            last = row['exit']
            units = D(row['units'])
            debit = units * D(row['buy']) * D('1.001') + charge
            credit = units * D(row['sell']) * D('.999') - charge
            require((debit, credit) == (D(row['debit']), D(row['credit'])), k)
            require(credit - debit == D(row['net']) <= fee_free(row) <= D(row['gross']), k)
            cash += credit - debit
            require(cash == D(row['settled']), k)
        saved = score[k]
        require(len(sales) == int(saved['sales']) and cash == D(saved['cash']), k)
        require(gross(sales) == cash + D(saved['cost']) == 8 + D(saved['gross']) > 8, k)
        refunded = 8 + sum(map(fee_free, sales))
        if refunded <= 8:
            under[k] = refunded
    require(under == {(72, 'restart', 'binance', 0): D('7.989877458'),
                      (72, 'restart', 'binance', 200): D('7.989915839')}, under)

    first = (24, 'full', 'binance', 0)
    require(D(score[first]['daily']) - gross(groups[first]) == D('.296148407506'), first)
    mid = (48, 'full', 'binance', 0)
    all_sales = groups[mid]
    retained = [row for row in all_sales if row['symbol'] != 'ZEC']
    totals = defaultdict(D)
    for row in all_sales:
        totals[row['symbol']] += D(row['gross'])
    require(max(totals, key=totals.get) == 'ZEC' and len(retained) == 43, mid)
    residual = 8 + sum(D(row['net']) for row in retained)
    require(residual == D(score[mid]['no_zec']) == D('7.779799671415'), mid)
    incorrect = residual + D(score[mid]['cost'])
    require(incorrect == D('8.0483993293') > 8 > gross(retained) == D('7.8837596585'), mid)
    require(incorrect - gross(retained) == D('.1646396708'), mid)
    require(8 + sum(map(fee_free, retained)) == D('7.831388305'), mid)
    witness = []
    for micro in (0, 200):
        row, = [r for r in groups[(48, 'full', 'binance', micro)]
                if r['decision'] == '2025-10-08T18:00Z' and r['symbol'] == 'ZEC']
        witness.append(row)
    base, extra = witness
    require((base['units'], extra['units']) == ('0.0035', '0.0034'), mid)
    require(D(base['debit']) == D('.6198287095') < D(base['cap']) <
            D(base['debit']) + D('.0002'), mid)
    for feed, count, repeated in [('kucoin', 91, 14), ('binance', 89, 16)]:
        for micro in (0, 200):
            def ids(window):
                return {tuple(row[f] for f in ('decision', 'symbol', 'entry', 'exit',
                                                'units', 'buy', 'sell', 'reason'))
                        for row in groups[(72, window, feed, micro)]}
            long, restart = ids('full'), ids('restart')
            require(len(long) == count < 100 and len(restart) == repeated and restart <= long,
                    (feed, micro))
    print('PIP-442 critic OK | 24 gross above $8 | 22 after fees alone | '
          '48h retained $7.8837596585 | 72h distinct sales 91/89 per setting')


if __name__ == '__main__':
    main()
