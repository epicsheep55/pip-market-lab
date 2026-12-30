"""Offline only. Run from the project root. Reads four previously checked public files and prints JSON."""
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal as D, ROUND_FLOOR, ROUND_CEILING
from pathlib import Path
import csv, hashlib, io, json, math

sources = [
  [
    "outputs/Pip-Market-Replay/Reviews.csv",
    "a64d32f1a5a8b2a45618fe804e56844536d931161a1c1e750293588d920bc921"
  ],
  [
    "outputs/Pip-Markets/Eight.csv",
    "428771709873292e32797ae96f36dd34f594c318916dcec1f2ff9783ede83c67"
  ],
  [
    "outputs/Pip-Markets/Days.csv",
    "f95bac6abbb7a6ec47b0fdf88454da3ebf708b534596a436184b070c68fcdfac"
  ],
  [
    "work/pip-market-qa/check-c2.json",
    "9480fcd304a24fc6ee41468462ddc38bd0a0b4bac14e1f64c726b2be7ff78398"
  ]
]
frozen = []
for name, expected in sources:
    raw = Path(name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Source differs from the reviewed snapshot: " + name)
    frozen.append(raw.decode('utf-8-sig'))

reviews, eight, days = [list(csv.DictReader(io.StringIO(s))) for s in frozen[:3]]
c2 = json.loads(frozen[3], parse_float=D)['events']
P, F, target = D('.82'), D('.998'), D('1.002')
def floor(x):
    return int(x.to_integral_value(rounding=ROUND_FLOOR))
def ceil(x):
    return int(x.to_integral_value(rounding=ROUND_CEILING))
def avg(xs):
    xs = list(xs)
    return sum(xs,D(0))/len(xs) if xs else None
def percent(x):
    return round(float(x)*100, 7)
def groups(rows, key):
    out = defaultdict(list)
    for r in rows:
        out[r[key]].append(r)
    return dict(sorted(out.items()))
def hit(r):
    return int(F*D(r['bid']) >= target*D(r['ask']))
def sensitivity(r, seconds):
    a,b=D(r['ask']),D(r['bid'])
    factor=F*b/a
    # The caller supplies a delayed quote. No assertion is made about the omitted path.
    return dict(symbol=r['symbol'],net_pct=percent(factor-1),hit=hit(r),
                remaining_cost_usdt=round(float(P*(factor-target)),10),
                per_side_breakpoint_bp=round(float((factor-target)/(factor+target))*10000,6),
                lag_after_900_seconds=round(float(seconds-900),6),
                log_move_to_flip_bp_per_sec=round(math.log(float(factor/target))*10000/float(seconds-900),6)
                if seconds>900 else None)
def layers(rows, factor):
    # Equal weight per qualified event versus the same-day mean. No threshold selection.
    by_day=groups(rows,'decision_utc')
    gaps,day_gaps=[],[]
    hits=covered=all_hits=0
    ways={0:1}
    for day,items in by_day.items():
        assert len(items)==7 and len({r['symbol'] for r in items})==7
        z=[int(D(r['sale'])*factor>=D(r['open'])*target) for r in items]
        selected=[h for h,r in zip(z,items) if r['qualified']=='1']
        all_hits+=sum(z)
        if not selected:
            continue
        covered+=1
        hits+=sum(selected)
        # Count all possible subsets of the same size on this date, conditional on this day’s seven marks.
        mult={k: math.comb(sum(z),k)*math.comb(7-sum(z),len(selected)-k)
              for k in range(len(selected)+1) if k<=sum(z) and len(selected)-k<=7-sum(z)}
        assert sum(mult.values())==math.comb(7,len(selected))
        nxt=defaultdict(int)
        for before,count in ways.items():
            for extra,weight in mult.items():
                nxt[before+extra]+=count*weight
        ways=nxt
        gaps.extend(h-avg(z) for h in selected)
        day_gaps.append(avg(selected)-avg(z))
    mean_draw=sum(k*w for k,w in ways.items())/sum(ways.values())
    assert abs(mean_draw-float(D(hits)-sum(gaps)))<1e-9
    def exact_quantile(numer):
        cum=0
        for k in sorted(ways):
            cum+=ways[k]
            if 1000*cum>=numer*sum(ways.values()):
                return k
    return dict(reference_mean_hits=round(mean_draw,7),reference_central_95_count=[exact_quantile(25),exact_quantile(975)],
                rows=len(rows),all_hits=all_hits,qualified=len(gaps),qualified_hits=hits,
                active_dates=covered,total_dates=len(by_day),hit_rate_pct=percent(D(hits)/len(gaps)),
                qualified_event_minus_same_date_family_pp=percent(avg(gaps)),
                equal_active_date_minus_same_date_family_pp=percent(avg(day_gaps)))

assert all(abs(100*(F*D(r['sale'])/D(r['open'])-1)-D(r['modeled_net_pct']))<D('0.00000001') for r in days)
snapshot=[sensitivity(r,D(r['seconds'])) for r in eight]
assert len(snapshot)==8 and all(D(r['minimum_usdt'])>P for r in eight)
measured=[r for r in c2 if r['state']=='measured']
pending=[r for r in c2 if r['state']=='waiting']
assert len(c2)==len(measured)+len(pending) and all(D(r['minimum'])>P for r in c2)
assert all(abs(100*(F*r['bid']/r['ask']-1)-r['change'])<D('1e-9') for r in measured)
blocks=groups(measured,'at')
assert len({r['at'] for r in pending})==len(pending) and all(r['at'] not in blocks for r in pending)
fractions=[avg(hit(r) for r in block) for block in blocks.values()]
s=sum(fractions)
n=len(blocks)
h=sum(map(hit,measured))
u=len(pending)
# Keep ties together and select using the previous included mark time only.
through=D('-1')
kept=[]
for start,block in blocks.items():
    if start<=through:
        continue
    through=max(r['mark'] for r in block)
    kept.append(dict(start=datetime.fromtimestamp(float(start),timezone.utc).isoformat(),
                     end=datetime.fromtimestamp(float(through),timezone.utc).isoformat(),
                     symbols=[r['symbol'] for r in block], hits=sum(map(hit,block)),
                     mean_individual_hit_pct=percent(avg(hit(r) for r in block)),
                     mean_mark_pct=float(avg(r['change'] for r in block))))
assert sum(len(g['symbols']) for g in kept)<=len(measured)
qa=dict(measured=len(measured),pending=u,observed_hits=h,measured_starts=n,
        event_bounds_pct=[percent(D(i)/len(c2)) for i in (h,h+u)],
        mean_within_start_bounds_pct=[percent(i/(n+u)) for i in (s,s+u)],
        event_measured_pct=percent(D(h)/len(measured)),equal_start_measured_pct=percent(s/n),
        marks_above=[sensitivity(r,r['mark']-r['at']) for r in measured if hit(r)],
        greedy_groups=kept,greedy_group_mean_hit_pct=round(sum(g['mean_individual_hit_pct'] for g in kept)/len(kept),7))
# Each recorded principal is kept separate. This is an at-par approximation only.
required=[]
for r in reviews:
    p,m,c=map(D,[r['screen_usdc'],r['immediate_net_usd'],r['round_trip_network_usd']])
    assert abs((1-m/p)*100-D(r['gap_pct']))<D('1e-10')
    rise=(target*p-m)/(m+c)
    assert abs((m+c)*(1+rise)-c-target*p)<D('1e-22')
    required.append(dict(cycle=r['cycle'],asset=r['asset'],principal=str(p),
                         proxy_gross_gain_pct=percent(rise),current_cost_screen=r['current']=='True'))
# Synthetic only. Minimums use pre-fee notionals. An entry fee in base units reduces resale quantity.
def grid(a,b,step,min_buy,min_sell,withheld):
    a,b,step,min_buy,min_sell,withheld=map(D,[a,b,step,min_buy,min_sell,withheld])
    nmax=floor(P/(a*step))
    sell_min=ceil(min_sell/(b*step))
    nmin=max(ceil(min_buy/(a*step)),ceil(D(sell_min)/(1-withheld)))
    enum=[n for n in range(1,nmax+1) if n*a*step>=min_buy and floor(n*(1-withheld))*b*step>=min_sell]
    assert (nmin<=nmax)==bool(enum) and (not enum or nmin==min(enum))
    return dict(required_steps=nmin,affordable_steps=nmax,size_admits_both=bool(enum))
trials=[grid('1','.95','.10','.80','.80','0'),grid('1','.98','.10','.70','.70','.002'),
        grid('1','1','.10','.80','.80','0')]
assert [t['size_admits_both'] for t in trials]==[False,False,True]
# Round net proceeds down. Distinguish a target on deployed principal from the entire cap.
assert D('.80162')>=D('.80')*target and D('.80162')+D('.02')<P*target
assert ceil((D('.80')+P*(target-1))*10**6)==801640
assert F*D('100.395')/D('100.005') < target < F*D('100.405')/D('99.995')
assert F*D('1.005')*D('.9995')/D('1.0005') < target < F*D('1.005')
min_micro=ceil(D(723662)*target+6129)
assert min_micro==731239
# One hypothetical fee illustrates a rounding reversal. The 0.2% model is not charged twice.
gross=D('.8234')
fee=gross*D('.002')
assert gross-fee>=P*target and gross-D(ceil(fee*100))/100<P*target
assert D(floor(gross*10**6)-ceil(fee*10**6))/10**6>=P*target
rounding=dict(gross=str(gross),fee_exact=str(fee),proceeds_exact=str(gross-fee),
              proceeds_fee_up_micro=str(gross-D(ceil(fee*10**6))/10**6),
              proceeds_fee_up_cent=str(gross-D(ceil(fee*100))/100))
out=dict(model='Historical price illustrations only. USDT valued at parity. One proceeds factor of 0.998 unless raw. Target +0.2%.',
         minimum_required_gross_pct=percent(target/F-1),eight=snapshot,c2=qa,
         ticket_minima_above_cap=dict(eight=len(eight),c2=len(c2)),
         days_raw=layers(days,D(1)),days_after_single_haircut=layers(days,F),
         review_sensitivity=required,
         frozen_USDC_floor=dict(min_micro=min_micro,gain_pct=percent(D(min_micro)/(D(723662)*D('.9680325452380952'))-1)),
         synthetic_step_checks=trials,synthetic_fee_rounding=rounding)
print(json.dumps(out,indent=2))
