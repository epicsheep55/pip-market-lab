"""Additional cross-checks against the frozen lead plan. No lead code or output read."""
from pathlib import Path
from collections import defaultdict
from decimal import Decimal as D, getcontext
import hashlib, csv, json, sys

assert sys.version_info[:2] == (3,12)
if not __debug__:
    raise SystemExit("Checks require assertions")
getcontext().prec = 75
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
proof = json.loads((HERE / 'Arithmetic.json').read_bytes())
W, P = D(4000), D(40000)
C = D('.01')


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dollars(x):
    return str(D(x).quantize(C))


def smooth():
    out = []
    for row in proof['rates']:
        a = 1+D(row['annual_pct'])/100
        q = D('1.1') if a == D('1.1')**12 else a**(D(1)/12)
        # Discount actual obligations back to month zero. Do not count principal as earnings.
        residual = lambda n: P - W*(1-q**(-n))/(q-1) if q != 1 else P - W*n
        full = next((n-1 for n in range(1,121) if residual(n) < 0),None)
        assert full is not None or q == D('1.1')
        first_short = (residual(full) * q**(full+1) if full is not None else None)
        out.append(dict(annual_pct=row['annual_pct'], retain_12=dollars(a*P), retain_16=dollars(q**16*P),
                        first_month=dollars(P*(q-1)), full=full, short_amount=dollars(first_short) if full is not None else None,
                        after_12=dollars(max(0,residual(12)*a)),
                        paid_12=dollars(full*W+first_short if full is not None and full < 12 else 12*W)))
    return out


def histories():
    results = {}
    for source in ('multi_asset/results/Months.csv', 'teams/compound_pay/Months.csv'):
        assert sha(LAB / source) == proof['inputs'][source]
        multi = source.startswith('multi')
        series = defaultdict(list)
        with (LAB / source).open(encoding='utf-8-sig',newline='') as f:
            for row in csv.DictReader(f):
                if multi and row['strategy'] not in ('cash','spy','qqq','blend','fixed_ai'):
                    continue
                if row['mode'] == ('retain' if multi else 'delayed'):
                    series[(row['strategy'],row['cost'],row.get('start','2016-01'))].append(row)
        assert len(series) == (15 if multi else 36)
        for key, rows in series.items():
            name = '_'.join((('241' if multi else '245'),) + key)
            dates = [r['month'] for r in rows]
            closing = [P]+[D(r['closing']) for r in rows]
            cash = [D(r['paid']) for r in rows]
            wealth = [v+sum(cash[:i]) for i,v in enumerate(closing)]
            gains = [v-u for u,v in zip(wealth,wealth[1:])]
            trailing = [v-u for u,v in zip(wealth,wealth[12:])]
            launch = [v-P for v in wealth[1:]]
            hit = lambda values, limit: [j for j,v in enumerate(values) if v >= limit]
            def status(occur, start=0):
                z = set(occur)
                first = min(z) if z else None
                retreat = next((n for n in range((first or 0)+1,len(dates)-start) if n not in z),None)
                return [len(z),dates[first+start] if z else None,dates[retreat+start] if z and retreat is not None else None]
            first_12 = gains[:12]
            later = gains[12:]
            active = [g for g,r in zip(gains,rows) if int(r.get('eligible','0'))]
            active_dates = [r['month'] for r in rows if int(r.get('eligible','0'))]
            results[name] = dict(
                end=dollars(closing[-1]), full=cash.count(W), paid=dollars(sum(cash)),
                gain=dollars(wealth[-1]-P), average=dollars((wealth[-1]-P)/len(rows)), months=len(rows),
                balance_12=dollars(closing[12]), balance_16=dollars(closing[16]),
                year1=dollars(launch[11]), month16=dollars(launch[15]), last12=dollars(trailing[-1]),
                hits=status(hit(gains, W)), annual_hits=status(hit(trailing, 12*W),11),
                since_hits=status([i for i,g in enumerate(launch) if g>=(i+1)*W]),
                losses=sum(g<0 for g in gains), worst=dollars(min(gains)),
                losses_12=sum(g<0 for g in first_12), worst_12=dollars(min(first_12)),
                losses_later=sum(g<0 for g in later), worst_later=dollars(min(later)),
                peak_annual=dollars(max(trailing)), lowest_annual=dollars(min(trailing)),
                peak_end=dates[trailing.index(max(trailing))+11],
                first_active=active_dates[0] if active else None, active_months=len(active),
                active_gain=dollars(sum(active)), active_losses=sum(g<0 for g in active),
                active_coverage=sum(g>=W for g in active), gap=dollars(sum(cash)-sum(active)),
                miss=next((dt for g,dt in zip(active,active_dates) if g<W),None),
                draw_12=dollars(sum(cash[-12:])), paid_net_12=dollars(sum(cash[-12:])-trailing[-1]))
    return results


out = dict(implementation=sha(Path(__file__)), plan=sha(HERE.parent/'Plan.md'), sealed=sha(HERE/'Arithmetic.json'),
           inflation={str(y):dict(needed=dollars(W*D('1.025')**y),
                                  buying_power=dollars(W/D('1.025')**y)) for y in (10,20)},
           draws=smooth(), histories=histories())
data = (json.dumps(out,indent=2)+'\n').encode()
dest = HERE/'Extra.json'
if dest.exists():
    assert dest.read_bytes() == data, 'Additional checks changed'
elif sys.argv[1:] == ['--seal']:
    with dest.open('xb') as f:
        f.write(data)
else:
    raise SystemExit("Missing receipt")
print(sha(dest),out['inflation'])
print(out['draws'][5],out['draws'][-2:])
for key in ('241_fixed_ai_standard_2016-01','241_blend_standard_2016-01','245_fixed_ai_standard_2016-01'):
    print(key,out['histories'][key])
