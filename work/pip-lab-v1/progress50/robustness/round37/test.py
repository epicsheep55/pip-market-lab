"""PIP-360. Run with Python 3.12 -B -I -S. The normal test is read-only."""
import subprocess
import sys
from pathlib import Path
from runpy import run_path
from decimal import Decimal as D, getcontext
from statistics import median

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pre import build, CASES, HOURS, OWNERS, PINS, ROOT, decode, digest, guard, packed, pinned, require, table

SEAL = '83117ab76947b71f63f14fcbe44b3ea0f324c7642ca99740005018660f6307e7'
GROUPS = ('all','zec','other')


def close(a,b):
    return abs(D(a)-D(b)) < D('1e-36')


def group(rows, tag):
    return [r for r in rows if tag == 'all' or (r['symbol']=='ZEC') == (tag=='zec')]


def identity(r):
    return (r['decision'],r['symbol'],r['entry'])


def delay_beats(c1, opening, exit_price):
    """Positive raw simple return exceeding the following raw simple return."""
    require(min(c1,opening,exit_price) > 0, 'missing or invalid price')
    return opening > c1 and opening ** 2 > exit_price * c1


def metrics(rows,h):
    prior, delay, held, ahead = [], [], [], 0
    for r in rows:
        c2,c1,o0,c0,o1 = (D(r[k]) for k in ('c2','c1','o0','c0','o1'))
        exit_price = D(r['marks'][h]['raw_exit'])
        prior.append((c1/c2-1)*100)
        delay.append((o1/c1-1)*100)
        held.append((exit_price/o1-1)*100)
        ahead += delay_beats(c1,o1,exit_price)
    return dict(prior_pct=sum(prior)/len(rows), delay_pct=sum(delay)/len(rows),
                hold_pct=sum(held)/len(rows), delay_median=median(delay), hold_median=median(held),
                beats=ahead)


def paired(cases,samples,window,feed,micro,tag,h):
    other = 'kucoin' if feed == 'binance' else 'binance'
    ids = {identity(r):r for r in cases[window,other,micro]}
    shared = group([r for r in cases[window,feed,micro] if identity(r) in ids],tag)
    n = len(shared)
    record = samples[window+'|'+micro][tag]
    require(n == record['n'] and record['different_units'] ==
            sum(D(r['units']) != D(ids[identity(r)]['units']) for r in shared), 'pair mismatch')
    stats, sample = metrics(shared,h), record[feed]
    require(close(stats['delay_pct'],sample['delay_pct']) and
            close(stats['prior_pct'],sample['prior_pct']) and
            close(stats['hold_pct'],sample['marks_pct'][str(h)]) and
            stats['beats'] == sample['positive_delay_beats'][str(h)], 'common percent mismatch')
    require(sum(D(r['units'])*(D(r['o1'])-D(r['c1'])) for r in shared)==D(sample['delay']) and
            sum(D(r['units'])*(D(r['c1'])-D(r['c2'])) for r in shared)==D(sample['prior']) and
            sum(D(r['marks'][h]['gross']) for r in shared)==D(sample['marks'][str(h)]),
            'common dollar mismatch')
    return dict(shared=n, shared_prior_pct=sample['prior_pct'], shared_delay_pct=sample['delay_pct'],
                shared_hold_pct=sample['marks_pct'][str(h)], shared_beats=stats['beats'])


def reconcile(cases, checks):
    name = 'robustness/round35/Cohorts.csv'
    previous = decode(pinned(ROOT/name, PINS[name]))
    saved = {tuple(row[k] for k in ('window','feed','micro','group','hour')):row for row in previous}
    require(len(saved) == len(previous) == 96,'prior census')
    out = []
    for key in CASES:
        window,feed,micro = key
        cid = '|'.join(key)
        for tag in GROUPS:
            rows = group(cases[key],tag)
            n = len(rows)
            ref, moves, split, signs = (checks[m][cid][tag] for m in
                                         ('median_day','peer_drop','extension','drawdown'))
            prior, delay = D(ref['prior']),D(ref['delay'])
            require(n == ref['n'] == moves['n'] == split['n'] == signs['n'] == split['elapsed_hours'],
                    'case census mismatch')
            if tag == 'all':
                audit = checks['critic']['cases'][cid]
                require((prior,delay) == (D(audit['prior']),D(audit['delay'])), 'archive audit mismatch')
            require(delay == D(moves['delay']) == D(split['delay']) ==
                    D(split['first_gap']) + D(split['within']) + D(split['last_gap']), 'gap identity')
            require(sum(a['n'] for a in signs['matrix'].values()) == n and
                    sum(D(a['delay']) for a in signs['matrix'].values()) == delay and
                    sum(D(a['holding']) for a in signs['matrix'].values()) == D(moves['marks']['1']['gross']),
                    'opposite directions')
            diffs = [D(r['units'])*(D(r['o1'])-D(r['c1'])) for r in rows]
            before = [D(r['units'])*(D(r['c1'])-D(r['c2'])) for r in rows]
            require(sum(diffs) == delay and sum(before) == prior,'raw price sums')
            for hour in HOURS:
                h = str(hour)
                original = saved.pop((*key,tag,h))
                held = moves['marks'][h]
                sale = checks['concentration'][cid][tag][h]
                omit = checks['omit_jump'][cid][tag][h]
                gross, net, cost = (D(sale[k]) for k in ('gross','net','cost'))
                require(n == int(original['n']) == sale['n'] == held['n'] == omit['n'], 'count mismatch')
                require(all(D(original[k]) == D(sale[k]) for k in ('gross','net','cost')) and
                        gross == D(held['gross']) == net + cost and
                        (prior,delay,0,0) == tuple(D(sale[k]) for k in
                        ('prior_move','delay_move','prior_cost','delay_cost')), 'prior result changed')
                require(cost == sum(D(sale[k]) for k in ('buy_drag','sell_drag','commissions','fixed'))
                        and D(sale['fixed']) == D(micro)*2*n/10**6, 'cost identity')
                stats = metrics(rows,hour)
                require(close(stats['prior_pct'],ref['prior_pct']) and close(stats['delay_pct'],ref['delay_pct'])
                        and close(stats['delay_pct'],moves['mean_pct']) and close(stats['hold_pct'],held['mean_pct'])
                        and close(stats['delay_median'],moves['median_pct'])
                        and close(stats['hold_median'],held['median_pct']), 'equal weighting')
                passes = sum(delay-d > max(0,gross-D(r['marks'][hour]['gross'])) for r,d in zip(rows,diffs))
                prior_passes = sum(delay-d > max(0,prior-p) for d,p in zip(diffs,before))
                require(omit['passes'] == passes and omit['prior_passes'] == prior_passes and
                        omit['original'] == (delay > max(0,gross)) and omit['original_prior'] ==
                        (delay > max(0,prior)), 'single omission check')
                common = paired(cases,checks['breadth'],*key,tag,hour)
                out.append(dict(window=window, feed=feed, micro=micro, group=tag, hour=h, n=n,
                                prior=prior, delay=delay, first_gap=split['first_gap'], within=split['within'],
                                last_gap=split['last_gap'], gross=gross, cost=cost, net=net,
                                prior_mean_pct=ref['prior_pct'], delay_mean_pct=moves['mean_pct'],
                                holding_mean_pct=held['mean_pct'], delay_median_pct=moves['median_pct'],
                                holding_median_pct=held['median_pct'], net_mean_pct=original['mean_pct'],
                                positive_delay=ref['delay_positive'], beats_holding=stats['beats'],
                                beats_prior=ref['positive_delay_beats_prior'], forward_1h=signs['forward'],
                                reverse_1h=signs['reverse'], omissions_pass=passes,
                                omissions_prior_pass=prior_passes, **common))
    require(not saved and len(out)==96,'incomplete output')
    return out


def main():
    guard()
    require(sys.argv[1:] in ([], ['seal']), 'run without options')
    require(digest((HERE/'Freeze.json').read_bytes()) == SEAL,'freeze changed')
    require(delay_beats(D(98),D(100),D('102.01')) and not delay_beats(D(100),D(110),D(121))
            and not delay_beats(D(99),D(98),D(95)),'unequal denominators')
    for name in OWNERS:
        subprocess.run([sys.executable,'-B','-I','-S','test.py'],cwd=HERE/name,
                       check=True,timeout=60,capture_output=True)
    cases, prices, counts = build()
    getcontext().prec = 65
    before = digest(packed({'|'.join(k):v for k,v in cases.items()}))
    checks = {}
    for name in OWNERS:
        checks[name] = run_path(str(HERE/name/'module.py'))['analyze'](cases)
        require(before == digest(packed({'|'.join(k):v for k,v in cases.items()})), 'modified purchases')
    coverage, critic = checks['horizons'], checks['critic']
    require(critic['checked']==coverage['rows']==949 and critic['unique']==coverage['unique']==len(prices)==407
            and coverage['distinct']==232 and coverage['fresh']==0 and coverage['unique_lots']==809
            and counts['missing']==0 and counts['reused']+counts['from_archive']==4*len(prices), 'bad coverage')
    rows = reconcile(cases, checks)
    outputs = {'Delay.csv':table(prices),'Summary.csv':table(rows)}
    checks['receipt'] = dict(freeze=SEAL, test=digest((HERE/'test.py').read_bytes()),
                             tests={n:digest((HERE/n/'test.py').read_bytes()) for n in OWNERS},
                             price_bars=counts, files={n:digest(v) for n,v in outputs.items()})
    outputs['Checks.json'] = packed(checks)
    for name,blob in outputs.items():
        if sys.argv[1:]:
            with (HERE/name).open('xb') as stream:
                stream.write(blob)
        require((HERE/name).read_bytes()==blob, 'changed evidence '+name)
        print(name, digest(blob))
    print('PASS 9 test suites, 949 ledger appearances, 407 unique delays, 96 cohorts, 0 missing')


if __name__ == '__main__':
    main()

