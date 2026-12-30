"""Independent post-close day and short-horizon arithmetic on released public CSVs."""
from pathlib import Path
from fractions import Fraction as F
from datetime import datetime
from statistics import mean,median
from hashlib import sha256
from collections import Counter
import json,csv
D=Path(__file__).resolve().parents[3]/'outputs'/'Pip-Markets'
def load(name):
    with (D/name).open('r',encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))
def doc(name):
    return json.loads((D/name).read_bytes())
def ts(value):
    return datetime.fromisoformat(value.replace('Z','+00:00')).timestamp()
def net(r,b=20):
    return (F(r['bid'])*F(10000-b,10000)/F(r['ask'])-1)*100
def check(x,y,tol=5.1e-8):
    assert abs(float(x)-float(y))<tol,(x,y)
def fmt(x):return round(float(x),9)
W=doc('tomorrow-lock.json')
assert sha256((D/'day-later.md').read_bytes()).hexdigest()==W['plan']['methods']['day-later.md']
SUMMARY=doc("DayLater.json")
R=load("DayLater.csv")
S=load("Eight.csv")
assert len(set((r['source'],r['symbol']) for r in R))==len(R)==511
assert len(S)==len({r['symbol'] for r in S})==8
assert max(ts(r['bid_utc']) for r in S)<W['created']<W['plan']['boundaries']['screen'][0]
for r in R:
    a,b=W['plan']['boundaries'][r['source']]
    start=ts(r['decision_utc'])
    assert abs(start+86400-a)<.001 and 0<=start-ts(r['quote_utc'])<=120
    assert (F(r['prior_pct'])>=F(7,10))==(r['prior_up_070']=='True')
    if not r['bid']:
        assert not r['modeled_net_pct']
        continue
    assert a<=ts(r['later_utc'])<=b
    for k,x in [('gross_pct',0),('modeled_net_pct',20),('worse_net_pct',50)]:
        check(r[k],net(r,x),5.1e-10)
    assert (net(r,0)>=F(7,10))==(r['new_up_070']=='True')
def table(a):
    v=[r for r in a if r['bid']]
    xs=[net(r) for r in v]
    n=len(a)
    positive=sum(x>0 for x in xs)
    miss=n-len(v)
    result=dict(listed=n,measured=len(v),missing=miss,positive=positive,
        minima_over_cap=sum(F(r['minimum'])>F(82,100) for r in a),
        raw=mean(net(r,0) for r in v),stress=mean(net(r,50) for r in v),
        median=median(xs),repeat=sum(net(r,0)>=F(7,10) for r in v),
        net=mean(xs),min_positive_pct=100*positive/n,max_positive_pct=100*(positive+miss)/n,
        without_largest_positive=(sum(xs)-max(xs))/(len(xs)-1))
    return result
checked=0
for name in ['screen','pilot']:
    for sample in ['all','judged']:
        for group in ['all','green','others']:
            v=[r for r in R if r['source']==name and (sample=='all' or r['rated']=='True')
               and (group=='all' or ((r['prior_up_070']=='True')==(group=='green')))]
            vals=table(v)
            gold=SUMMARY[name]['totals'][sample][group]
            assert vals.keys()==gold.keys()
            for k in vals:
                check(vals[k],gold[k],5.1e-7 if k.endswith('_pct') else 5.1e-8);checked+=1
P={r['symbol']:r for r in R if r['source']=='pilot'}
pairs=[]
for r in S:
    s=r['symbol']; d=P[s]
    assert r['snapshot_utc']==d['decision_utc'] and r['ask_utc']==d['quote_utc']
    assert F(d['ask'])==F(r['ask']) and F(r['minimum_usdt'])==F(d['minimum'])==5
    assert r['yes']==d['yes'] and r['wait']==d['pending']=='0'
    short=net(r);day=net(d)
    check(F(r['modeled_net_pct']),short,5.1e-7)
    check(F(r['gross_pct']),net(r,0),5.1e-7)
    check(F(r['modeled_pnl_on_0_82_usdt']),short*F(82,10000),5.1e-9)
    check(ts(r['bid_utc'])-ts(r['snapshot_utc']),r['seconds'],.0011)
    pairs.append(dict(symbol=s,short=fmt(short),day=fmt(day),difference_pp=fmt(day-short)))
def compare(rows):
    x=[net(r) for r in rows]
    return {'n':len(x),'mean':fmt(mean(x)),'positive':sum(v>0 for v in x),'median':fmt(median(x)),
            'without_best':fmt((sum(x)-max(x))/(len(x)-1))}
paired_diff=[net(P[r['symbol']])-net(r)for r in S]

# One retrospective diagnostic fixed before computing this panel. Compare the same
# seven ex-BTC pilot names with contemporaneous BTC, using only the earliest opening
# batch per UTC hour. Keep incomplete batches unknown. No refills or optimization.
T=load('Teams.csv')
measured=[r for r in T if r['observations']=='measured']
published=load('Vote-counts.csv')[0]
assert len(T)==int(published['signals']) and len(measured)==int(published['measured'])
assert len({(r['symbol'],r['opened_utc']) for r in T})==len(T)
for r in measured:
    check(r['net_pct'],net(r),5.1e-9)
    if r['btc_net_pct']:check(F(r['edge_pp']),net(r)-F(r['btc_net_pct']),1.01e-8)
check(published['after_020'],mean(net(r) for r in measured))
assert min(ts(r['opened_utc']) for r in T)>max(ts(r['bid_utc']) for r in S)
assert max(ts(r['checked_utc']) for r in measured)<min(ts(r['later_utc']) for r in P.values())
peers=set(P)-{'BTCUSDT'}
def premium(rows):
    btc=next(net(r)for r in rows if r['symbol']=='BTCUSDT')
    own=[net(r) for r in rows if r['symbol'] in peers]
    return dict(n=len(own),basket=fmt(mean(own)),btc=fmt(btc),net_above_btc_pp=fmt(mean(own)-btc),above_btc=sum(v>btc for v in own))
eligible=[r for r in T if r['symbol']in peers]
windows=[]
for hour in sorted({r['opened_utc'][:13] for r in eligible}):
    a=[r for r in eligible if r['opened_utc'][:13]==hour]
    anchor=min(r['opened_utc'] for r in a)
    # Opening cut fixed at minute 42 to reserve the entire 18-minute measurement horizon.
    if int(anchor[14:16])>=42:continue
    first=[r for r in a if r['opened_utc']==anchor]
    windows.append(first)
kept=[]
for w in windows:
    if not all(r['observations']=='measured' and r['btc_net_pct'] for r in w):continue
    assert all(900<=ts(r['checked_utc'])-ts(r['opened_utc'])<=1080 and r['opened_utc'][:13]==r['checked_utc'][:13] for r in w)
    kept.append([mean(net(r) for r in w),mean(F(r['btc_net_pct']) for r in w)])
def matched_panel(x):
    diff=[a-b for a,b in x]
    return dict(n=len(x),net_pct=fmt(mean(a for a,b in x)),btc_pct=fmt(mean(b for a,b in x)),
                advantage_pp=fmt(mean(diff)),median_pp=fmt(median(diff)),above_cash=sum(a>0 for a,b in x),
                above_btc=sum(e>0 for e in diff),omit_max_edge_pp=fmt((sum(diff)-max(diff))/(len(diff)-1)))
control=dict(short=premium(S),day=premium(list(P.values())),published_short_all=compare(measured),
             published_short_aggregate=dict(Counter(r['observations'] for r in T)),
             measured_short_names=len(set(r['symbol'] for r in measured)),pilot_peers_later_rows=len(eligible),
             hours_after_cutoff=len(windows),unresolved_batches=len(windows)-len(kept),comparison=matched_panel(kept))

# Recalculate the published 120-day comparison as a separate consistency check.
DAYS=doc('Days.json')
H=load('Days.csv')
cal=sorted(set(r['decision_utc']for r in H))
assert len(cal)==120 and len(H)==840
for i,t in enumerate(cal):
    group=[r for r in H if r['decision_utc']==t]
    assert len({r['symbol'] for r in group})==len(group)==7
    assert ts(t)-ts(cal[0])==i*86400
    for r in group:
        assert ts(r['entry_utc'])==ts(t)+3600 and ts(r['exit_utc'])==ts(t)+90000
        rise=100*(F(r['current_close'])/F(r['prior_close'])-1)
        check(r['prior_pct'],rise,5.1e-9)
        r.update(bid=r['sale'],ask=r['open'])
        assert (rise>=F(7,10))==(r['qualified']=='1')
        for k,b in [('raw_pct',0),('modeled_net_pct',20),('stress_net_pct',50)]:check(r[k],net(r,b),5.1e-9)
daily={}
for name,dates in [('first60',cal[:60]),('last60',cal[60:]),('full',cal)]:
    diff=[]
    for t in dates:
        a=[net(r)for r in H if r['decision_utc']==t and r['qualified']=='1']
        b=[net(r)for r in H if r['decision_utc']==t and r['qualified']=='0']
        if a and b:diff.append(mean(a)-mean(b))
    gold=DAYS[name]['matched']
    assert gold['days_with_both']==len(diff)
    check(gold['vs_other'],mean(diff),5.1e-9)
    daily[name]=dict(days_with_both=len(diff),advantage_pp=fmt(mean(diff)))
assert len(paired_diff)==8 and min(paired_diff)>0 and F(19,10)<mean(paired_diff)<2
print(json.dumps(dict(historical=daily,control=control,checks=checked,short=compare(S),day=compare(list(P.values())),pairs=pairs,delta=fmt(mean(paired_diff)),minimum_delta=fmt(min(paired_diff)),paired_change_omit_largest=fmt((sum(paired_diff)-max(paired_diff))/7))))
