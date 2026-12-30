"""Second implementation of PIP-291. Decimal index units and proportional redemptions.

Run python -B -I -S rebuild.py test for invented fixtures.
For the full replay, pass the path of the exact authorized ZIP in place of test.
No network use. Outputs only summary statistics.
"""
from decimal import Decimal as D, getcontext
from statistics import median
from itertools import accumulate
from math import prod
from pathlib import Path
from datetime import datetime, timezone
import json
import sys

HERE = Path(__file__).resolve().parent
TEAM = HERE.parent
sys.path.insert(0, str(HERE))
from cash_check import START, PAY, payments_summary, test_payments
from read_local import archive_bytes, matrix, test_matrix, label, seq, check, digest

getcontext().prec = 44
ONE = D(1)
FIRST = seq(192701)
LAST = seq(202610)
RECENT = seq(201601) - FIRST
HORIZONS = (12, 16, 126)
COST = {
    'free': (0, 0, 0),
    'matched': (20, 10, 10),
    'base': (20, 10, 2),
    'stress': (50, 50, 5),
}
BPS = D('0.0001')
PLAN_HASH = 'ad4746b7871cca85e1b04f685e71cb91a23c36e4d02c03abd2f36d3285ab7856'
CHALLENGE_HASH = '3147d81126b3e6fe7f32ea57e176f4b5b87f90e1c788f53380fa68d156ac95fe'
ZIP_HASH = '3e998f9accb367c4085a889757fd9e36aa0e24734393f4a5aa11f8a6f9cea9f1'
FILES = ['rebuild.py','cash_check.py','read_local.py','Challenge.md']


def hashes():
    return {name: digest((HERE / name).read_bytes()) for name in FILES}


def read(path):
    receipt = json.loads((TEAM/'Source.json').read_text(encoding='utf-8-sig'))
    check(receipt['zip_sha256'] == ZIP_HASH, 'Unexpected source version')
    text = archive_bytes(path, ZIP_HASH, receipt['csv_sha256'])
    groups = {
        'VW': matrix(text, 'Value Weight Returns -- Monthly', 'return', FIRST, LAST),
        'EW': matrix(text, 'Average Equal Weighted Returns -- Monthly', 'return', FIRST, LAST),
    }
    firms = matrix(text, 'Number of Firms in Portfolios', 'count', FIRST, LAST)
    top = [row[-1] for row in firms.values()]
    scope = {'months':len(firms), 'observed_returns':sum(10*len(v) for v in groups.values()),
             'top_min':int(min(top)), 'top_max':int(max(top)), 'top_median':float(median(top)),
             'all_min':int(min(map(sum,firms.values()))), 'all_max':int(max(map(sum,firms.values())))}
    return groups, scope


def index(growth):
    """Price stream of one reference unit, before external drag. Index zero is launch."""
    return list(accumulate(growth, lambda x,y:x*y, initial=ONE))


def indices(rows):
    """Buy 10 decile indices once for drift, or equal-weight their price relatives for blend."""
    deciles = [index(ONE + x / 100 for x in col) for col in zip(*rows)]
    top = [ONE + row[-1] / 100 for row in rows]
    blend = [ONE + sum(row) / 1000 for row in rows]
    return deciles, {'top':top, 'blend':blend}


def raw_basket(deciles, growth, basket, start, length):
    if basket == 'drift':
        units = [D('0.1') / p[start] for p in deciles]
        values = [sum(num * p[t] for num, p in zip(units, deciles))
                  for t in range(start + 1, start + length + 1)]
        return [ONE] + values
    return index(growth[basket][start:start+length])


def sold_indices(raw, c_bps, drag_bps):
    """Liquidating price per fund unit after one sale fee and accumulated monthly drag."""
    multiplier = index([ONE - drag_bps * BPS] * (len(raw)-1))
    sale = ONE - c_bps * BPS
    buy_units = START / (ONE + c_bps * BPS)
    return [v * sale * k for v, k in zip(raw, multiplier)], buy_units


def redeem(price, initial_units, saving, span=60):
    """No cash sleeve. Sell only the exact units needed to meet one payment."""
    remaining = initial_units
    saved = remaining * price[saving]
    low = saved
    paid = 0
    spent_future = D(0)
    end_index = saving + span
    end_price = price[end_index]
    for t in range(saving, end_index):
        if remaining * price[t] >= START + PAY:
            units = PAY / price[t]
            remaining -= units
            paid += 1
            spent_future += PAY * end_price / price[t]
            assert remaining * price[t] >= START - D('1e-26')
        low = min(low, remaining * price[t+1])
    end = end_price * remaining
    # All redemptions grown to the endpoint reconcile back to the unspent account.
    assert abs(end + spent_future - initial_units * end_price) < D('1e-25')
    return saved, end, paid, low


def report_spending(rows):
    summary = payments_summary([r[:3] for r in rows], 60)
    summary['n'] = summary.pop('count')
    summary['all_paid_always_above'] = sum(n == 60 and low >= START for s,b,n,low in rows)
    summary['joint'] = sum(n == 60 and low >= START and b >= s for s,b,n,low in rows)
    summary['misses'] = sum(60-n for _,_,n,_ in rows)
    summary['median_saved'] = float(median(s for s,_,_,_ in rows))
    return summary


def drawdowns(wealth):
    peak, loss = START, D(0)
    output = {}
    for j, value in enumerate(wealth[1:127],1):
        if value > peak:
            peak = value
        elif value < peak * (ONE-loss):
            loss = ONE - value / peak
        if j in HORIZONS:
            output[j] = loss
    return output


def ending_stats(ends, length, draw):
    low, high = min(ends), max(ends)
    goal = START + PAY*length
    success = [v >= goal for v in ends]
    run = sum(ok and (i == 0 or not success[i-1]) for i, ok in enumerate(success))
    return {'n':len(ends), 'median':float(median(ends)), 'min':float(low), 'max':float(high),
            'min_start':label(FIRST + ends.index(low)), 'max_start':label(FIRST + ends.index(high)),
            'losses':sum(v < START for v in ends), 'hits':sum(success), 'worst_dd':float(draw),
            'runs':run, 'separate_n':len(ends[::length]), 'separate_hits':sum(success[::length])}


def omitted(growth, start, length):
    """Gross price multiples of removed positive months. Inputs remain untouched."""
    gains = sorted((v for v in growth[start:start+length] if v > ONE), reverse=True)
    return {k:prod(gains[:k], start=ONE) for k in [1,3]}


def matched(wealth, payment):
    differences = [new-old for old,new in zip(wealth[:126],wealth[1:127])]
    return {'m12':float(wealth[12]), 'm16':float(wealth[16]), 'm126':float(wealth[126]),
            'm130':float(wealth[130]), 'losses':sum(v<0 for v in differences),
            'hits_4000':sum(v >= PAY for v in differences), 'worst_month':float(min(differences)),
            'worst_date':label(FIRST + RECENT + differences.index(min(differences))),
            'paid':payment[2], 'saved':float(payment[0]), 'spend_end':float(payment[1]),
            'spend_gain':float(payment[1] - payment[0] + PAY * payment[2])}


def scenario(prices, omissions, cost, drag):
    proceeds = {n:[] for n in HORIZONS}
    worst = {n:D(0) for n in HORIZONS}
    cash = {66:[],126:[]}
    removed = {n:[] for n in (1,3)}
    paid_removed = {n:0 for n in (1,3)}
    recent = None
    for start, raw in enumerate(prices):
        net, units = sold_indices(raw, cost, drag)
        wealth = [START] + [units*p for p in net[1:]]
        for n, decline in drawdowns(wealth).items():
            proceeds[n].append(wealth[n])
            worst[n] = max(worst[n], decline)
        if len(net) < 127:
            continue
        cash[66].append(redeem(net,units,66))
        if start == RECENT:
            recent = matched(wealth, cash[66][-1])
        if len(net) >= 187:
            cash[126].append(redeem(net,units,126))
        if omissions:
            for k,multiple in omissions[start].items():
                removed[k].append(wealth[126] / multiple)
                if len(net) >= 187:
                    test = redeem(net, units / multiple, 126)
                    paid_removed[k] += test[2] == 60
    out = {str(n):ending_stats(proceeds[n],n,worst[n]) for n in HORIZONS}
    out['paired_12'] = sum(min(a,b) >= START + PAY*12
                           for a,b in zip(proceeds[12], proceeds[12][12:]))
    out['recent'] = recent
    for n in cash:
        out[f'spend_{n}'] = report_spending(cash[n])
    if omissions:
        for k,values in removed.items():
            out[f'remove_{k}'] = {'median':float(median(values)),
                                  'hits':sum(v >= START + PAY*126 for v in values),
                                  'all_paid':paid_removed[k],
                                  'recent':float(values[RECENT])}
    return out, proceeds, removed


def full(rows):
    deciles, growth = indices(list(rows.values()))
    results, pairs, amount, reduced = {}, {}, {}, {}
    for basket in ['top','blend','drift']:
        starts = range(len(rows)-11)
        prices = [raw_basket(deciles,growth,basket,i,min(186,len(rows)-i)) for i in starts]
        adverse = {i:omitted(growth[basket],i,126) for i in range(len(rows)-125)} if basket in growth else {}
        for name, (cost, top, other) in COST.items():
            out, data, stresses = scenario(prices,adverse,cost,top if basket=='top' else other)
            results[f'{name}/{basket}'] = out
            amount[(name,basket)] = data
            if basket == 'top':
                reduced[name] = stresses[3]
    for name in COST:
        a, b = (amount[(name,k)] for k in ('top','blend'))
        pairs[name] = {str(n):sum(x>y for x,y in zip(a[n],b[n])) for n in HORIZONS}
        pairs[name]['top_removed3_gt_blend'] = sum(x>y for x,y in zip(reduced[name],b[126]))
        pairs[name]['median_gap_126'] = float(median(x-y for x,y in zip(a[126],b[126])))
    rates = [ONE - (b/a)**(ONE/126)
             for a,b in zip(amount[('free','top')][126], amount[('free','blend')][126])]
    return results, pairs, {'median':float(median(rates)), 'recent':float(rates[RECENT]),
                            'negative':sum(r < 0 for r in rates)}


def test():
    checks = {**test_matrix(), **test_payments()}
    flat = [ONE] * 15
    price, units = sold_indices(flat,20,0)
    assert abs(price[-1] * units - START*998/1002) < D('1e-30')
    price, units = sold_indices(flat,0,10)
    assert price[13] == D('.999')**13
    at = [ONE, D('1.10'),D('.55')]
    assert redeem(at,START,1,1) == (D(44000),D(20000),1,D(20000))
    under = [ONE, D('1.09999'),D('1.10')]
    assert redeem(under,START,1,1)[2] == 0
    assert redeem([ONE,D('1.1'),D('1.1'),D('1.21')],START,1,2)[2] == 1
    assert redeem([ONE,D('1.1'),D('1.21'),D('1.21')],START,1,2)[2] == 2
    # Opposite prices distinguish rebalanced shares from a held group index.
    rows = [[D(100)]*5 + [D(-50)]*5, [D(-50)]*5 + [D(100)]*5]
    dec, growth = indices(rows)
    assert raw_basket(dec,growth,'blend',0,2)[-1] == D('1.5625')
    assert raw_basket(dec,growth,'drift',0,2)[-1] == ONE
    assert raw_basket(dec,growth,'top',0,2)[1] == D('0.5')
    assert omitted([D('1.1'),D('1.2'),D(1),D('0.5')],0,4) == {1:D('1.2'),3:D('1.32')}
    assert drawdowns([START,START*2,START] + [START]*10)[12] == D('.5')
    return {**checks, 'entry_sale_and_drag':'passed','payout_clock':'passed',
            'principal_risk':'passed','rebalancing':'passed','omissions':'passed','drawdown':'passed'}


def main(argv):
    fixtures = test()
    if argv == ['test']:
        print(json.dumps(fixtures))
        return
    check(digest((TEAM/'Plan.md').read_bytes()) == PLAN_HASH,'Protocol mismatch')
    check(hashes()['Challenge.md'] == CHALLENGE_HASH,'Challenge mismatch')
    if argv == ['seal']:
        with (HERE/'Seal.json').open('x',encoding='utf-8') as fh:
            json.dump({'plan':PLAN_HASH,'source':ZIP_HASH,'files':hashes(),'utc':datetime.now(timezone.utc).isoformat()},fh,indent=2)
        return
    seal = json.loads((HERE/'Seal.json').read_text(encoding='utf-8'))
    check(seal['files'] == hashes(),'Unsealed checker')
    if argv == ['check']:
        saved = json.loads((HERE/'Rebuilt.json').read_text(encoding='utf-8'))
        assert saved['fixtures'] == fixtures and saved['seal'] == seal
        assert len(saved['cases']) == 24 and len(saved['pairs']) == 2
        print('Replay record and synthetic tests verified')
        return
    path, = argv
    groups, scope = read(path)
    out = {'scope':scope, 'cases':{}, 'pairs':{}, 'drag':{}, 'seal':seal, 'fixtures':fixtures}
    for name, values in groups.items():
        results, pairs, rates = full(values)
        out['cases'].update({f'{name}/{k}':v for k,v in results.items()})
        out['pairs'][name] = pairs
        out['drag'][name] = rates
    out['utc'] = datetime.now(timezone.utc).isoformat()
    with (HERE/'Rebuilt.json').open('x',encoding='utf-8') as fh:
        json.dump(out,fh,indent=2)
        fh.write('\n')
    print(json.dumps(scope))


if __name__ == '__main__':
    main(sys.argv[1:])
