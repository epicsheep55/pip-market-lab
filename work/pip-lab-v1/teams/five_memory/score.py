"""Match each retained calendar to its baseline and equal-count expectation."""
from collections import Counter, defaultdict
from fractions import Fraction
from pathlib import Path
from hashlib import sha256
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay as r
COVERAGE = '46514ab5c777bf937e485e8b31d3d5d0d8088d33cd947c014ee6a1e82e9b253b'


def inputs():
    doc = json.loads(r.pinned(HERE/'Coverage.json', COVERAGE))
    r.need(doc['method'] == r.h(HERE/'replay.py') and r.h(HERE/'Plan.md') == doc['plan'] == r.PLAN)
    return doc['paths']


def fraction(x):
    return [x.numerator, x.denominator]


def account(events, filtered, stress):
    cash = r.START
    fixed = 12400 if stress else 6200
    finished = []
    reason, when = 'complete', None
    counts = Counter(skipped=0, canceled=0, missing=0, closed=0, unaffordable=0)
    for e in events:
        if filtered and e['gate'] == 'skip':
            counts['skipped'] += 1
            continue
        if e['size'] + fixed > min(cash//10, 820000):
            counts['unaffordable'] += 1
            reason, when = 'capacity', e['decision']
            break
        if e['kind'] == 'no_entry':
            counts['canceled'] += 1
            continue
        if e['kind'] == 'unpriced':
            counts['missing'] += 1
            reason, when = 'unknown', e['decision']
            break
        pnl = r.value_after(e['size'], e['ratio'], stress)
        if not stress:
            r.need(pnl == e['net'])
        cash += pnl
        finished.append(pnl)
        counts['closed'] += 1
    counts['after_halt'] = len(events)-sum(counts.values())
    r.need(cash == r.START + sum(finished) and counts['after_halt'] >= 0)
    return dict(n=len(finished), net=sum(finished), wins=sum(p>0 for p in finished),
                status=reason, halted=when, settled_cash=cash,
                end_cash=None if reason=='unknown' else cash,
                biggest=max(finished,default=None), counts=dict(counts))


def exposure(events):
    strata = defaultdict(list)
    total = Fraction(0)
    forced = 0
    priced = 0
    info = {}
    for e in events:
        if e['net'] is None:
            continue
        priced += 1
        if e['gate'] in ('cold','unavailable'):
            total += e['net']
            forced += 1
        else:
            strata[e['size']].append((e['gate']=='keep', e['net']))
    varied = False
    for size, sales in sorted(strata.items()):
        n = len(sales)
        k = sum(flag for flag, _ in sales)
        varied |= 0 < k < n
        whole = sum(p for _, p in sales)
        total += Fraction(k*whole,n)
        info[str(size)] = {'eligible': n, 'draw': k, 'pool_net': whole}
    return total, dict(flexible=varied, required=forced, priced=priced, strata=info)


def evaluate(row):
    events = row['events']
    base = account(events, False, False)
    memory = account(events, True, False)
    sb = account(events, False, True)
    sm = account(events, True, True)
    r.need(base['status'] == ('unknown' if row['original_unresolved'] else 'complete'))
    valid = base['status'] == memory['status'] == 'complete'
    stress = valid and sb['status'] == sm['status'] == 'complete'
    whole, detail = exposure(events)
    less = memory['net'] - max(0, memory['biggest'] or 0)
    delta = memory['net'] - base['net']
    selection = memory['net'] - whole
    reduction = whole - base['net']
    r.need(selection + reduction == delta)
    if valid:
        r.need(memory['n'] == detail['required'] + sum(x['draw'] for x in detail['strata'].values()))
    conditions = {'complete': valid, 'hundred': valid and memory['n'] >= 100,
                  'cash': valid and memory['net'] > 0, 'base': valid and delta > 0,
                  'sol': valid and row['sol'] is not None and memory['net'] > row['sol'],
                  'without_win': valid and less > 0, 'stress': stress and sm['net'] > 0,
                  'exposure': valid and selection > 0}
    return dict(label=row['label'], decisions=[[e['decision'],e['gate']] for e in events],
                base=base, memory=memory, stress_base=sb, stress_memory=sm, sol=row['sol'],
                stress_sol=row['stress_sol'], valid=valid, stress_valid=stress,
                without_win=less, without_highest_sale=None if not memory['n'] else memory['net'] - memory['biggest'],
                equal_count=fraction(whole) if valid else None, exposure_design=detail,
                delta=delta if valid else None,
                activity_effect=fraction(reduction) if valid else None,
                selection_effect=fraction(selection) if valid else None,
                conditions=conditions, pass_window=all(conditions.values()))


def summary(sub):
    good = [x for x in sub if x['valid']]
    active = [x for x in good if x['memory']['n']]
    flexible = [x for x in good if x['exposure_design']['flexible']]
    def counts(items):
        return {'closed': sum(x['base']['n'] for x in items),
                'retained':sum(x['memory']['n'] for x in items),
                'maximum': max([0]+[x['memory']['n'] for x in items])}
    def median(seq):
        a = sorted(seq)
        if not a:
            return None
        return float((a[(len(a)-1)//2]+a[len(a)//2])/2)
    return dict(paths=len(sub), complete=len(good), unknown=sum(r['base']['status']=='unknown' for r in sub),
                capacity=sum(r['memory']['status']=='capacity' for r in sub),
                exposure=counts(good), noncomparable=counts([r for r in sub if not r['valid']]),
                inactive=len(good)-len(active), winning=sum(x['memory']['net']>0 for x in active),
                losing=sum(x['memory']['net']<0 for x in active), active=len(active),
                over_base=sum(x['delta']>0 for x in good), over_sol=sum(x['conditions']['sol'] for x in good),
                positive_without_best=sum(x['without_win']>0 for x in good),
                over_base_and_cash=sum(x['delta']>0 and x['memory']['net']>0 for x in good),
                variable_groups=len(flexible),
                above_thin=sum(x['selection_effect'][0]>0 for x in flexible),
                below_thin=sum(x['selection_effect'][0]<0 for x in flexible),
                higher_cost_complete=sum(x['stress_valid'] for x in good),
                higher_cost_win=sum(x['conditions']['stress'] for x in good),
                stress_base_capacity=sum(x['stress_base']['status']=='capacity' for x in sub),
                stress_memory_capacity=sum(x['stress_memory']['status']=='capacity' for x in sub),
                median_delta=median([x['delta'] for x in good]),
                median_selection=median([Fraction(*x['selection_effect']) for x in good]),
                median_activity=median([Fraction(*x['activity_effect']) for x in good]),
                goal100=sum(x['conditions']['hundred'] for x in good),
                qualify=sum(x['pass_window'] for x in good))


def main():
    source = inputs()
    paths = {k:evaluate(v) for k,v in source.items() if not k.endswith('/explore')}
    r.need(len(paths)==48)
    overview = {}
    for group in ('majors','solana','all'):
        for stage in ('validation','later'):
            rows = [v for k,v in paths.items() if k.endswith(stage) and (group=='all' or k.startswith(group))]
            overview[group+'/'+stage] = summary(rows)
    both = [k[:-len('/later')] for k,v in paths.items() if k.endswith('/later') and
            v['pass_window'] and paths[k[:-len('/later')]+'/validation']['pass_window']]
    doc = dict(plan=r.PLAN,coverage=COVERAGE,scoring=r.h(Path(__file__)),paths=paths,
               dates_are_fresh=False,overview=overview,joint=both)
    r.save('Scores.json',doc)
    print(json.dumps(overview,indent=1))


if __name__ == '__main__':
    r.need(sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    main()
