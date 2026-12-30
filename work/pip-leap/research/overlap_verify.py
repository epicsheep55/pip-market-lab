"""Check only the six frozen public files. No live resources or record changes."""
import csv, io, json, hashlib
from collections import Counter
from datetime import datetime as dt, timezone, timedelta
from decimal import Decimal as D
from pathlib import Path
import statistics as st

root = Path.cwd()
files = ['outputs/Pip-Market-Replay/Method.md','outputs/Pip-Market-Replay/Reviews.csv',
         'outputs/Pip-Markets/Eight.csv','outputs/Pip-Markets/Days.csv',
         'outputs/Pip-Markets/Release.md','work/pip-market-qa/check-c2.json']
raw = [(root / f).read_bytes() for f in files]
def rows(i):
    return list(csv.DictReader(io.StringIO(raw[i].decode('utf-8-sig'))))
def iso(t):
    return t.isoformat().replace('+00:00', 'Z')
def parse(s):
    return dt.fromisoformat(s.replace('Z','+00:00')).replace(tzinfo=timezone.utc)
def epoch(n):
    return dt.fromtimestamp(n, timezone.utc)
def syms(items):
    return sorted({r['symbol'] for r in items})
def ends(values):
    values = list(values)
    return [min(values),max(values)]
def avg(items, name):
    return st.fmean(r[name] for r in items)

reviews,eight,days = map(rows,[1,2,3])
qa = json.loads(raw[5])
events = qa['events']
c = [r for r in events if r['state']=='measured']
pending = [r for r in events if r['state']!='measured']
peers = [r for r in c if r['symbol']!='BTCUSDT']
windows = []
for r in reviews:
    t = parse(r['utc'])
    start = t.replace(minute=t.minute//5*5,second=0) + timedelta(minutes=5)
    windows.append(dict(cycle=r['cycle'],asset=r['asset'],vote=iso(t),entry=iso(start),
                        end_upper=iso(start+timedelta(minutes=15)),trigger=r['model_trigger'],
                        net_usd=r['price_model_net_usd']))
assert len({r['cycle'] for r in reviews})==len(reviews)==7
assert all(D(w['net_usd'])<0 for w in windows)
assert all(parse(a['end_upper'])<parse(b['entry']) for a,b in zip(windows,windows[1:]))
R = dict(windows=windows,fees=sum(D(r['round_trip_network_usd']) for r in reviews),
         net={k:sum(D(r['price_model_net_usd']) for r in reviews if k=='all' or r[k]=='True')
              for k in ('all','current','tight')}, votes=Counter(r['yes'] for r in reviews))
assert all(abs(100*(1-D(r['immediate_net_usd'])/D(r['screen_usdc'])) - D(r['gap_pct']))<D('1e-10') for r in reviews)
R['screen_principal_sum_usdc']=sum(D(r['screen_usdc']) for r in reviews)
R['immediate_proceeds_sum_usd']=sum(D(r['immediate_net_usd']) for r in reviews)
R['displayed_shortfall_sum_at_par']=R['immediate_proceeds_sum_usd']-R['screen_principal_sum_usdc']
R['same_cycles_for_all_scenarios']=all(all(r[k] for k in ['immediate_net_usd','price_model_net_usd','one_pct_worse_usd','locked_deposits_net_usd']) for r in reviews)
R['filters']={k:[r['cycle'] for r in reviews if r[k]=='True'] for k in ('current','tight','price_filter','repeat_filter')}
R['filters']['time_machine']=[r['cycle'] for r in reviews if r['timemachine_paths']]
R['filters']['two_account_opening_stop']=[r['cycle'] for r in reviews if r['two_new_accounts']=='opening stop']
R['price_net_ex_freenet_usd']=sum(D(r['price_model_net_usd']) for r in reviews if r['asset']!='Freenet')
assert all(r['one_new_account']=='fresh size required' for r in reviews)
assert '208,224' in raw[0].decode('utf-8-sig') and '0.0510475' in raw[0].decode('utf-8-sig')
assert 'Only confirmed fills' in raw[4].decode('utf-8-sig')
for r in eight:
    assert abs((parse(r['bid_utc'])-parse(r['snapshot_utc'])).total_seconds()-float(r['seconds']))<.001
    ideal = (D('.998')*D(r['bid'])/D(r['ask'])-1)*D('.82')
    assert abs(D(r['modeled_pnl_on_0_82_usdt'])-ideal)<D('.000000005')
loss = [r for r in eight if D(r['modeled_pnl_on_0_82_usdt'])<0]
def pnl(rr):
    return sum(D(r['modeled_pnl_on_0_82_usdt']) for r in rr)
E = dict(symbols=syms(eight),losers=syms(loss),loser_votes=Counter(r['yes'] for r in loss),
         negative_usdt=pnl(loss),all_usdt=pnl(eight),snapshots=sorted({r['snapshot_utc'] for r in eight}),
         asks=ends(r['ask_utc'] for r in eight),bids=ends(r['bid_utc'] for r in eight),
         seconds=ends(float(r['seconds']) for r in eight),
         quote_elapsed=ends((parse(r['bid_utc'])-parse(r['ask_utc'])).total_seconds() for r in eight),
         minima=sorted({r['minimum_usdt'] for r in eight}))
E['total_pretend_per_name_tickets_usdt']=D('.82')*len(eight)
E['net_ex_worst']=E['all_usdt']-min(D(r['modeled_pnl_on_0_82_usdt']) for r in eight)
E['gross_signs']=Counter(('positive' if D(r['gross_pct'])>0 else 'negative' if D(r['gross_pct'])<0 else 'flat') for r in eight)
assert len(days)==len({(r['symbol'],r['decision_utc']) for r in days})==840
assert all(parse(r['exit_utc'])-parse(r['entry_utc'])==timedelta(days=1) for r in days)
H = dict(rows=len(days),symbols=syms(days),starts=len({r['decision_utc'] for r in days}),
         qualified=sum(int(r['qualified']) for r in days),
         decisions=ends(r['decision_utc'] for r in days),exits=ends(r['exit_utc'] for r in days),
         with_eight=sorted(set(syms(days))&set(syms(eight))))
assert all(abs(r['edge']-(r['change']-r['btc']))<1e-7 for r in c)
assert all(abs((.998*r['bid']/r['ask']-1)*100-r['change'])<1e-7 for r in c)
C = dict(total=len(events),measured=len(c),pending=[(r['symbol'],iso(epoch(r['at'])),r['state']) for r in pending],
         as_of=qa['metrics']['utc'],minima=sorted({r['minimum'] for r in events}),
         starts=ends(iso(epoch(r['at'])) for r in events),marks=ends(iso(epoch(r['mark'])) for r in c),
         unique_measured_starts=len({r['at'] for r in c}),symbols=syms(c),
         distinct_events=len({(r['symbol'],r['team'],r['at']) for r in events}),
         up=sum(r['change']>0 for r in c),down=sum(r['change']<0 for r in c),
         mean_pct=avg(c,'change'),n_matched=len(peers),matched_mean_pct=avg(peers,'change'),
         matched_btc_pct=avg(peers,'btc'),relative_pp=avg(peers,'edge'),beat=sum(r['edge']>0 for r in peers),
         shared_eight=sorted(set(syms(eight))&set(syms(c))),shared_loss=sorted(set(syms(loss))&set(syms(c))),
         peer_edge_ex_TAO_pp=avg([r for r in peers if r['symbol']!='TAOUSDT'],'edge'),
         mean_ex_best_pct=avg(sorted(c,key=lambda r:r['change'])[:-1],'change'))
assert len(c)==qa['summary']['measured'] and len(peers)==qa['summary']['matched']
assert abs(C['relative_pp']-qa['summary']['delta_vs_btc'])<=0.000005
assert C['distinct_events']==len(events) and all(e['mark'] is None for e in pending)
C['tao_n']=sum(r['symbol']=='TAOUSDT' for r in c)
C['positive_symbols']=[r['symbol'] for r in c if r['change']>0]
gaps = dict(day_exit_to_review=(parse(windows[0]['vote'])-parse(H['exits'][1])).total_seconds(),
            review_latest_exit_to_eight=(parse(E['asks'][0])-parse(windows[-1]['end_upper'])).total_seconds(),
            eight_final_bid_to_c2=(parse(C['starts'][0])-parse(E['bids'][1])).total_seconds())
assert all(v>0 for v in gaps.values())
print(json.dumps(dict(reviews=R,eight=E,days=H,check_c2=C,gap_seconds=gaps,
                      sha256={f:hashlib.sha256(b).hexdigest() for f,b in zip(files,raw)}),default=str,indent=2))
