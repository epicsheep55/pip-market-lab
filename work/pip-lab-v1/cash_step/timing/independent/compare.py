"""Compare after the independent calculation is locked. Run with Python 3.12 -B."""
from audit import HERE, LAB, FULL, YEARS, GOAL, calculate, lock, rows, money, allocate, json, hashlib
from math import comb

study = HERE.parent
lock()
for base, src in [(study, 'Receipt.json'), (LAB, 'Freeze.json')]:
    for name, expected in json.loads((study/src).read_text()).items():
        assert hashlib.sha256((base/name).read_bytes()).hexdigest()==expected, name

summary, tables = calculate()
prior = json.loads((HERE/'Calculation.json').read_text())
assert prior['summary'] == json.loads(json.dumps(summary))
assert prior['cents_sha256']==hashlib.sha256(
    ','.join(money(v) for values in tables.values() for v in values).encode()).hexdigest()
unchecked = {(name,s) for name in tables for s in range(FULL+1)}
for row in rows(study/'Values.csv'):
    name, s = row['cost']+'/'+row['omit'], int(row['mask'])
    unchecked.remove((name,s))
    late = [str(y) for i,y in enumerate(YEARS) if s & (1<<i)]
    assert row['late_years'].split()==late and len(late)==int(row['late_count'])
    assert row['end']==money(tables[name][s]) and int(row['pass_target'])==(tables[name][s]>=GOAL)
assert not unchecked

cases, dominant = {}, set(YEARS)
for name, v in tables.items():
    shares = allocate(v)
    years = {}
    for i,y in enumerate(YEARS):
        one, rest = v[1<<i], v[FULL^(1<<i)]
        # After scoring, challenge whether any other schedule reverses the sign.
        sign = 1 if y in (2016,2020) else -1
        assert all(sign*(v[s|(1<<i)]-v[s])>0 for s in range(1024) if not s & (1<<i))
        years[str(y)] = dict(average_effect=money(shares[i]), half=shares[i]*2>v[0]-v[-1],
                             only_early=money(rest), only_late=money(one),
                             removes=one<GOAL<=v[0], restores=v[-1]<GOAL<=rest)
    cases[name] = dict(early=money(v[0]), late=money(v[-1]), difference=money(v[0]-v[-1]),
                       early_first_only=money(v[FULL-1]), by_year=years,
                       by_count={str(n):dict(size=comb(10,n),hits=count)
                                 for n,count in enumerate(summary[name]['passes'])})
    if name.endswith('/none'):
        dominant &= {int(y) for y,r in years.items() if r['removes'] and r['half']}
        assert [s for s,z in enumerate(v) if s.bit_count()==2 and z<GOAL]==[(1<<3)|(1<<8)]
        print(name,'pair 2019 + 2024',money(v[264]),'2019 share',f'{shares[3]/(v[0]-v[-1]):.3%}')
    else:
        assert all(z<GOAL for z in v)
assert json.loads((study/'Results.json').read_text())==dict(cases=cases,dominant=sorted(dominant))
print('Matched 4,096 calendars and outcomes, 44 count groups and 40 contributions.')
