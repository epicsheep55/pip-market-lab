"""PIP-297. Reconcile nominal calendar-year totals, local files only."""
from pathlib import Path
from collections import Counter, defaultdict
import csv
import hashlib
import importlib.util
import io
import json
import sys

HERE = Path(__file__).resolve().parent
STUDY = HERE.parents[1]/'company_only'
LAB = STUDY.parents[1]


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(name, data):
    path = HERE/name
    check(path.resolve() == path and path.parent == HERE, 'destination changed')
    raw = data.encode('ascii')
    if not path.exists():
        with path.open('xb') as out:
            out.write(raw)
    check(path.read_bytes() == raw, f'changed evidence {name}')
    return digest(path)


def read(name):
    with name.open('r', encoding='ascii', newline='') as f:
        return list(csv.DictReader(f))


def table(name, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, list(rows[0]), lineterminator='\n')
    w.writeheader()
    w.writerows(rows)
    return save(name, buf.getvalue())


def main():
    check(sys.version_info[:2] == (3,12), 'Python 3.12 required')
    pins = {
        STUDY/'Seal.json':'fde1cee11edc1ed7d48fbee469f9ddd446cd2dc1ef120923c80bdf7785e390c5',
        STUDY/'results/Signals.csv':'452107c270438f74732416234a5a7b32144f30d5ff2da3f2ec46ee49a2286985',
        HERE/'Plan.md':'8b0b969475f0b5cfaf702fb6779c192dac118bc9ac42a0ebba607dea048c581f',
        HERE/'comparisons.csv':'a0963aa1c58dc04e3841efaf6601c118842743a856dae299ef990247b350c471',
    }
    for f, h in pins.items():
        check(digest(f) == h, f.name)
    for short, h in json.loads((STUDY/'Seal.json').read_bytes())['files'].items():
        check(digest(LAB/short) == h, short)
    spec = importlib.util.spec_from_file_location('old', STUDY/'study.py')
    old = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(old)
    universe, spans, _ = old.history()
    prices = {d: p for block in spans for d,p in block}
    last = {int(d[:4]):d for d in prices if d[5:7] == '12'}
    annual = {}
    for y in range(2015, 2021):
        start, end = last[y-1], last[y]
        complete = set(universe).intersection(*(p.keys() for d,p in prices.items() if start<=d<=end))
        annual[y] = {s:100*(prices[end][s]/prices[start][s]-1) for s in complete}
    data = read(HERE/'comparisons.csv')
    public = {(r['ticker'],int(r['year'])):float(r['return_pct']) for r in data}
    check(len(public) == len(data) == 44 and all(r['basis']=='total' and
          r['url']=='https://totalrealreturns.com/n/'+r['ticker'] for r in data), 'references')
    slots = [r for r in read(STUDY/'results/Signals.csv') if r['group']=='all' and int(r['year'])<=2020]
    roles, order = defaultdict(list), []
    for entry in slots:
        y = int(entry['year'])
        picks = entry['top'].split('+')
        local = sorted(annual[y-1], key=lambda s:(-annual[y-1][s],s))
        check(local[:5]==picks and len(local)==int(entry['eligible']), 'rank drift')
        check((last[y-2], last[y-1])==(entry['begin'],entry['signal']), 'date drift')
        tested = [s for s in picks if s != 'DHR']
        for s in tested:
            roles[s,y-1].append(f'prior{y}')
            roles[s,y].append(f'forward{y}')
        ordered = sorted(tested, key=lambda s:(-public[s,y-1],s))
        lower = public[tested[-1],y-1]-.005
        order.append(dict(year=y, checked='+'.join(tested), same_order=tested==ordered,
                          local_sixth=local[5], sixth_pct=round(annual[y-1][local[5]],7),
                          fifth_low_minus_local_sixth_pp=round(lower-annual[y-1][local[5]],7) if len(tested)==5 else '',
                          unverified_pick='DHR' if len(tested)==4 else ''))
    check(set(public)==set(roles), 'unmatched years')
    totals = []
    for (s,y), ref in sorted(public.items()):
        local = annual[y][s]
        gap = local-ref
        label = 'rounding' if abs(gap)<=.005 else 'near' if abs(gap)<=.10 else 'investigate'
        totals.append(dict(ticker=s,year=y,begin=last[y-1],end=last[y],roles='+'.join(roles[s,y]),
                           local_pct=f'{local:.8f}', published_pct=f'{ref:.2f}', difference_pp=f'{gap:.8f}',
                           status=label, extreme=(min(local,ref)<=-40 or max(local,ref)>=100)))
    counts = Counter(r['status'] for r in totals)
    summary = dict(input_sha256={f.relative_to(LAB).as_posix(): h for f,h in pins.items()},
                   calculation_sha256=digest(HERE/'compare.py'), tickers=len(set(s for s,y in public)),
                   distinct=len(totals), roles=sum(map(len,roles.values())), counts=counts,
                   extreme=sum(x['extreme'] for x in totals), same_order=sum(x['same_order'] for x in order),
                   outputs={'Differences.csv':table('Differences.csv',totals),'Rank.csv':table('Rank.csv',order)})
    save('Evidence.json', json.dumps(summary,indent=2,sort_keys=True)+'\n')
    print(summary)


if __name__=='__main__':
    main()
