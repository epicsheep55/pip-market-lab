"""Supplement for PIP-233. Derive within-month drawdowns from the fixed comparison."""
from pathlib import Path
from datetime import datetime, timezone
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import *
from challenge import SCOPE

SEAL = ROOT / 'DrawdownSeal.json'


def losses(points):
    """A point is (session, type, amount). The opening cash is first."""
    peak = points[0]
    worst = {}
    for p in points:
        if p[2] > peak[2]:
            peak = p
        loss = peak[2] - p[2]
        for name, amount in [('dollars',loss), ('percent',100 * loss / peak[2])]:
            if name not in worst or amount > worst[name]['decline']:
                worst[name] = dict(peak=peak[0], peak_at=peak[1], high=peak[2], trough=p[0],
                                   trough_at=p[1], low=p[2], decline=amount)
    return dict(points=len(points), marks=digest(encode(points)), **worst)


def marks(path, index, labels, prices):
    cost = path[0]['cost']
    fixed, rate = FEE[cost]
    points = [(path[0]['start'], 'opening', INITIAL)]
    monthly = points[:]
    count = 0
    last = points[0][0]
    units = F(0)
    for row in path:
        start, end = row['start'], row['end']
        need(last == start and start < end and row['cost'] == cost, 'month order')
        left, right = index[start], index[end]
        need(row['close'] == prices[right], 'close')
        if row['active']:
            q = (row['value'] + fixed) / (prices[right] * (1 - rate))
            if units == 0:
                capital = points[-1][2]
                debit = q * prices[left] * (1 + rate) + fixed
                need(debit == capital, 'entry')
                points.append((start,'entry',q * prices[left] * (1 - rate) - fixed))
                count += 1
            else:
                need(q == units, 'unexplained resizing')
            for d in range(left + 1,right + 1):
                points.append((labels[d], 'close', q * prices[d] * (1 - rate) - fixed))
            units = F(0) if row['sold'] else q
        else:
            need(not units and row['value'] == points[-1][2], 'idle interval changed')
            for d in range(left + 1,right + 1):
                points.append((labels[d], 'close', row['value']))
        need(points[-1][2] == row['value'] and units == row['units'], 'endpoint')
        monthly.append(points[-1])
        last = end
    need(units == 0, 'exposure')
    daily = [p for p in points if p[1] != 'entry']
    need(len(daily) == index[last] - index[points[0][0]] + 1 and count == sum(r['sold'] for r in path),
         'coverage')
    for p in points:
        need(p[2] >= 0, 'negative hypothetical value')
    results = dict(monthly=losses(monthly),daily=losses(daily),with_entries=losses(points))
    for k in ('dollars','percent'):
        need(all(results[x][k]['decline'] <= results[y][k]['decline']
                 for x,y in [('monthly','daily'),('daily','with_entries')]), 'drawdown order')
    return results


def reconstruction(ds, cols, report):
    sets = defaultdict(list)
    for row in report['months']:
        sets[row['cost'] + '/' + row['strategy']].append(row)
    labels = list(map(str,ds))
    idx = {d:i for i,d in enumerate(labels)}
    paths = {k:marks(rows,idx,labels,cols['SPY']) for k,rows in sets.items()}
    for key, path in paths.items():
        ref = report['summary'][key]['all']
        need(ref['peak_loss'] == path['monthly']['dollars']['decline']
             and ref['peak_pct'] == path['monthly']['percent']['decline'], 'monthly check')
    return paths


def demo():
    idx = {'A':0, 'B':1, 'C':2, 'D':3, 'E':4}
    labels = list(idx)
    prices = list(map(F,[100,105,110,33,110]))
    inputs = [dict(period='Month1',signal_date='Earlier',start='A',end='C',px=F(100),close=F(110)),
              dict(period='Month2',signal_date='B',start='C',end='E',px=F(110),close=F(110))]
    m = []
    for cost in FEE:
        for active in [[True,True],[False,False],[True,False],[False,True]]:
            rows = run(inputs,active,'check',cost)
            paths = marks(rows,idx,labels,prices)
            if active == [True,True]:
                need(paths['daily']['percent']['decline'] > 70
                     and paths['monthly']['percent']['decline'] == 0
                     and paths['daily']['dollars']['trough'] == 'D'
                     and rows[0]['value'] == rows[1]['value']
                     and paths['with_entries']['points'] == 6, 'temporary crash')
            if active == [False,False]:
                need(all(x['percent']['decline'] == 0 and x['points'] in (3,5)
                         for x in paths.values()),'cash only')
            if active == [True,False]:
                need(paths['with_entries']['dollars']['decline'] > 0
                     and paths['daily']['dollars']['decline'] == 0, 'entry costs')
            if active == [False,True]:
                need(paths['daily']['percent']['decline'] > 70
                     and paths['monthly']['percent']['decline'] < 1, 'partial exposure')
            m.append(paths)
    return dict(paths=len(m),fingerprint=digest(encode(m)))


def seals():
    files = ['losses.py','DrawdownPlan.md','challenge.py','Before.json']
    return dict(files={f:digest((ROOT/f).read_bytes()) for f in files},cases=demo(),preflight=SCOPE)


def main():
    cmd, *rest = sys.argv[1:]
    audit(SCOPE)
    check = seals()
    if cmd == 'freeze':
        need(not rest and not SEAL.exists(), 'already frozen')
        check['time_utc'] = datetime.now(timezone.utc).isoformat(timespec='seconds')
        print('scope',save(SEAL,encode(check)),check['cases']['paths'])
        return
    need(cmd == 'replay' and len(rest) == 5, 'usage')
    pin, label, src, sourcepin, cutoff = rest
    record = SEAL.read_bytes()
    method = json.loads(record)
    method.pop('time_utc')
    need(digest(record) == pin and method == check, 'supplement drift')
    result = official(src,sourcepin,cutoff)
    raw = Path(src).read_bytes()
    need(digest(raw) == sourcepin, 'archive drift')
    paths = reconstruction(*table(raw,cutoff), result)
    proof = dict(as_of=cutoff, prices=sourcepin, seal=pin, outcomes=paths, method=SCOPE)
    print('drawdowns',len(paths),save(basename(label),encode(proof)))


if __name__ == '__main__':
    main()
