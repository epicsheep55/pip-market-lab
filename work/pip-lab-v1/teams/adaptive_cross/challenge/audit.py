"""Second arithmetic path. Checks previously generated artifacts, without repricing."""
import csv
import datetime
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROLES = ('SPY','QQQ','AI','Mix','Trend','Relative')
LEDGERS = ('Adaptive','Equal','Matched')
MONTHS = [str(datetime.date(y,m,1))[:7] for y in range(2020,2027) for m in range(1,13)][:78]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


def insist(ok, where):
    if not ok:
        raise ValueError(where)


def close(left, right, tolerance=0.00000051):
    insist(abs(left-right)<=tolerance, (left, right))


def run():
    insist(sys.version_info[:2] == (3,12), 'version')
    summary = json.loads((HERE/'Results.json').read_text())
    for path, sha in summary['inputs'].items():
        insist(digest(HERE.parent/path)==sha, path)
    insist(digest(HERE/'Attribution.csv')==summary['monthly_sha256'], 'monthly sha')
    attributed = {(row['cost'],row['month']):row for row in read(HERE/'Attribution.csv')}
    check_count = 0
    checked_windows = 0
    values = defaultdict(dict)
    for row in read(HERE.parent/'Months.csv'):
        if row['span']=='Long' and row['mode']=='Keep' and row['policy'] in ROLES+LEDGERS:
            values[row['cost'],row['policy']][row['month']] = float(row['liquid'])
    tally = {}
    for c in ('Base','Stress'):
        # Rebuild from monthly multipliers, not past-level ratios.
        growth = {}
        for name in ROLES+LEDGERS:
            v = [40000] + [values[c,name][m] for m in MONTHS]
            growth[name] = [end/start for start,end in zip(v,v[1:])]
        selected = []
        paper = []
        by_name = defaultdict(list)
        for i in range(6,78):
            scores = [math.prod(growth[r][i-6:i]) for r in ROLES]
            ranking = sorted(range(6), key=lambda j:-scores[j])
            positive = [j for j in ranking if scores[j]>1]
            included = positive[:2]
            selected.append(set(included))
            r = [10000*(growth[p][i]-1) for p in ROLES]
            paper.append(r)
            entry = attributed[c,MONTHS[i]]
            insist(entry['picked'].split()==[ROLES[j] for j in included], 'picks')
            insist(entry['eligible'].split()==[ROLES[j] for j in positive], 'positive ordering')
            u = sum(r)/6
            half = len(included)/2
            # Return edge as a dot product of relative weights and net results.
            rel = [0.5*(j in included) - half*(j in positive)/max(1,len(positive)) for j in range(6)]
            chosen = sum(r[j] for j in included)/2
            rank = math.sumprod(r,rel)
            eligible = chosen-rank-u*half
            a,h,m = (10000*(growth[p][i]-1) for p in LEDGERS)
            fields = dict(ranking=rank, eligibility=eligible, idle=u*(half-1),
                          chosen_vs_matched=chosen-u*half, residual=a-h-chosen+u,
                          actual_vs_matched=a-m, matched_vs_equal=m-h, actual_vs_equal=a-h)
            for key,val in fields.items():
                close(val,float(entry[key+'_bp']),1e-8)
                by_name[key].append(val)
                check_count += 1
        for period, lo, hi in (('All',0,72),('Early',0,42),('Late',42,72)):
            report = summary[c][period]
            n = hi-lo
            for key, monthly in by_name.items():
                close(math.fsum(monthly[lo:hi])/n, report['mean_bp'][key])
            rank = by_name['ranking'][lo:hi]
            if report['choices']:
                close((math.fsum(rank)-report['best']['ranking_bp'])/(n-1),
                      report['without_best_bp'], 0.00000056)
            for key in LEDGERS:
                close(100*(math.prod(growth[key][lo+6:hi+6])-1), report['actual_returns_pct'][key])
            expected = actual = 0
            # Average over all date-to-identity pairings within each slot count.
            for k in (1,2):
                idx = [j for j in range(lo,hi) if len(selected[j])==k]
                if not idx:
                    continue
                actual += sum(paper[j][p] for j in idx for p in selected[j])/(2*n)
                expected += sum(paper[j][p] for j in idx for i in idx for p in selected[i])/(2*n*len(idx))
            close(actual-expected, report['rotations']['timing_bp'])
            counts = Counter(ROLES[p] for s in selected[lo:hi] for p in s)
            insist(report['selections']=={p:counts[p] for p in ROLES}, 'counts')
            checked_windows += 1
        tally[c] = len(selected)
    out = dict(scored_selections=tally, matched_monthly_values=check_count,
               windows=checked_windows, arithmetic='float, prior multiplier products, weight dot products, pairings',
               files={s:digest(HERE/s) for s in ('audit.py','Methods.json','Attribution.csv','Results.json')})
    encoded = (json.dumps(out,indent=2)+'\n').encode('ascii')
    path = HERE/'Audit.json'
    if path.exists():
        insist(path.read_bytes()==encoded, 'changed audit')
    else:
        path.write_bytes(encoded)
    print(json.dumps(out))


if __name__=='__main__':
    run()
