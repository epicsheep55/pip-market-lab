"""Compare a saved Decisions preview with original pool records and fixed-path ledgers."""
import csv, datetime, gzip, hashlib, io, itertools, json, re, sys
from pathlib import Path
from decimal import Decimal
from fractions import Fraction

assert sys.version_info[:2] == (3, 12)
here = Path(__file__).resolve().parent
lab = here.parents[2]
tag = sys.argv[1]
assert re.fullmatch('[0-9a-f]{12}', tag)
digest = lambda data: hashlib.sha256(data).hexdigest()
sources = {}
def get(name):
    path = (lab / name).resolve()
    assert path.is_relative_to(lab)
    b = path.read_bytes()
    sources[name] = digest(b)
    return b
def read(name):
    return json.loads(get(name))
def rows(name):
    b = get(name)
    return csv.DictReader(io.StringIO((gzip.decompress(b) if name.endswith('.gz') else b).decode('utf-8-sig')))

src = get('decision_lab/Lab-'+tag+'.html')
page_hash = digest(src)
assert page_hash.startswith(tag)
page = src.decode('utf8')
d = json.JSONDecoder().raw_decode(page.split('const D=', 1)[1])[0]
cash = 8_000_000
review = dict(scope='Independent review of panels 1 and 2', preview_sha256=page_hash, inputs=sources,
              test_sha256=digest(Path(__file__).read_bytes()), python=sys.version.split()[0])
review['admission'] = []
review['paths'] = []
pool_data = {r['clock']: r for r in d['pool']}
assert sorted(pool_data) == ['00:10', '00:33', '23:20', '23:43']
for time, folder, part in [('00:10', 'creative_pools', 'opening'), ('23:20', 'creative_pools', 'late'),
                           ('00:33', 'pools_later', 'opening'), ('23:43', 'pools_later', 'late')]:
    prefix = 'teams/'+folder+'/'
    orig = read(prefix+part+'.json')
    sup = read(prefix+'Supplement.json')['results'][part]
    ad = orig['admission']
    p = pool_data[time]
    assert orig['admitted'] == 0 and orig['unchanged_cash'] == cash
    assert ad['allowance'] == cash // 10 < 400_000 + ad['provisional'] == ad['minimum_required']
    assert all(ad[key] == val for key, val in p['admission'].items())
    dated, = [j for j in sup['dated'] if j['rate'] == 5080]
    assert all(not a['estimate_fits'] and a['bridge_needed'] and a['reserve'] > 800_000 for a in dated['attempts'])
    assert p['october'] == dated['attempts'][0]['reserve']
    review['admission'].append(dict(clock=time, minimum=ad['minimum_required'], october=p['october'], admitted=0))
    for cost in (75,150):
        instant = [j['post_buy']['receipt']-(ad['minimum_immediate_receipt']-589_000)
                   for j in sup['immediate'] if j['haircut_bps'] == cost]
        assert instant == p['cases'][str(cost)]['instant'] and max(instant) < 589_000
    for setting in orig['conditional']:
        key, fee = setting['setup'], str(setting['haircut_bps'])
        strict, = [i for i in setting['cases'] if i['cover'] == 'strict']
        for rule in ('clock', 'separate'):
            lots = strict[rule]['rows']
            panel = p['cases'][fee][key][rule]
            assert [j['rank'] for j in lots] == [1,2,3]
            assert len(panel['trades']) == 3
            for j, shown in zip(lots,panel['trades']):
                assert all(j.get(k) == v for k,v in shown.items())
                assert j['paid'] == 620_000+j['buy_fee']+j['bridge']+j['target']
                if j.get('signal') is not None:
                    assert j['due'] == j['signal']+2 <= 15
                if j['status'] == 'sold':
                    assert j['recovered']-j['paid'] == j['change']
                else:
                    assert j['missing_at'] in range(1,16) and j['recovered'] is None and j['change'] is None
            closed = [j for j in lots if j['status'] == 'sold']
            paid = sum(j['paid'] for j in lots)
            fixed = sum(j['bridge']+j['target'] for j in lots)
            back = sum(j['recovered'] for j in closed)
            final = cash-paid+back if len(closed)==3 else None
            exp = dict(paid=paid,locked=fixed,recovered=back,closed=len(closed),cash=cash-paid+back,
                       terminal=final,change=None if final is None else final-cash,
                       unresolved=3-len(closed),wins=sum(j['change'] > 0 for j in closed),entries=3,declined=0)
            assert all(panel[k] == v for k,v in exp.items())
            review['paths'].append(dict(clock=time,setup=key,fee=fee,rule=rule,**exp,
                                        negative_receipts=[j['recovered'] for j in closed if j['recovered'] < 0]))
assert len(review['paths']) == 32 and sum(a['terminal'] is None for a in review['paths']) == 10

review['thresholds'] = {}
for mode in ('post_buy','unchanged'):
    grid = {}
    for time, part, fee in [('00:10','opening',10422),('23:20','late',10528)]:
        for row in rows('teams/reverse_costs/Grid-'+part+'.csv.gz'):
            cost = int(row['cut_bps'])
            if row['reserves'] != mode or cost > 75:
                continue
            key = (time, int(row['rank']), cost)
            assert key not in grid and row['state']=='priced'
            pre = int(row['before_network_micro'])
            after = int(row['after_network_micro'])
            assert pre - fee == after
            grid[key] = pre, after
    assert len(grid) == 456
    for cell in d['conversions'][mode]:
        assert cell['returns'] == [grid[cell['clock'],cell['rank'],cost][1] for cost in range(76)]
    common = {}
    for name, idx, cutoff in [('exact',1,589000),('rounded',0,599600)]:
        counts = [sum(pair[idx]>=cutoff for key,pair in grid.items() if key[2]==k) for k in range(76)]
        assert counts == sorted(counts,reverse=True)
        common[name] = dict(cost_max_bps=max(k for k,n in enumerate(counts) if n==6),pass_counts_0_to_75=counts)
    assert common['exact']['cost_max_bps'] == 48
    assert common['rounded']['cost_max_bps'] == (47 if mode=='post_buy' else 46)
    review['thresholds'][mode] = dict(**common, weakest_opening_3_pre_and_post_fees_at_47=grid['00:10',3,47],
                                     lowest_at_48=min(v[1] for key,v in grid.items() if key[2]==48),
                                     best_after_fees=max(v[1] for v in grid.values()))

market = read('three_places/Reference.json')['market']
mins = {item['symbol']:int(Decimal(item['notional'][0]['minNotional'])) for item in market}
assert all(item['asof'].startswith('2026-12-28') for item in market)
assert len(mins) == 12 and mins['DOGEUSDT'] == 1 and sorted(mins.values()) == [1]+[5]*11
review['venue_check'] = dict(date='2026-12-28',min_usdt=mins,eligible_62_cent_assets=0)
review['long'] = []
for folder, modes in [('three_places',('Keep','Hold')),('teams/relative_cash',('Absolute','Relative')),
                      ('teams/creative_patience',('Wait','Once'))]:
    def groups(name):
        out = {}
        for r in rows(folder+'/'+name+'.csv'):
            if r.get('excluded') or r['mode'] not in modes or r.get('basket','BNB+BTC+ETH') != 'BNB+BTC+ETH':
                continue
            out.setdefault((r['window'],r['cost'],r['mode']),[]).append(r)
        return out
    sales = groups('Sales')
    daily = groups('Daily')
    denied = groups('Denied' if 'patience' in folder else 'Declined')
    for k in itertools.product(('early','later'),('standard','stress'),modes):
        w,c,m = k
        net = [int(j['net']) for j in sales[k]]
        fees = sum(int(j['costs']) for j in sales[k])
        gross = sum(int(j['gross']) for j in sales[k])
        assert all(int(j['gross']) == int(j['net']) + int(j['costs']) for j in sales[k])
        assert all(int(j['stake']) == 620000 and int(j['fixed'])==(6200 if c=='standard' else 12400) for j in sales[k])
        best = max([0]+net)
        peak, worst = cash, Fraction(0)
        start = datetime.date(2020 if w=='early' else 2024,1,1)
        for n,r in enumerate(daily[k]):
            assert r['date'] == (start + datetime.timedelta(days=n)).isoformat()
            equity = int(r['equity'])
            peak = max(peak,equity)
            worst = max(worst,Fraction((peak-equity)*100,peak))
        assert len(daily[k]) == (1461 if w=='early' else 1065)
        assert equity == cash + sum(net)
        assert int(r['positions']) == 0
        exp = dict(sales=len(net),wins=sum(x>0 for x in net),gross=gross,fees=fees,net=sum(net),
                   rejected=len(denied.get(k,[])),final=equity,without_best=sum(net)-best)
        a = d['long'][w+'-'+c][m]
        assert all(a[key]==v for key,v in exp.items())
        assert abs(a['drawdown']-float(worst)) < 1e-8
        review['long'].append(dict(window=w,cost=c,mode=m,**exp,removed_gain=best,peak_drawdown=float(worst),
                                   days=len(daily[k])))
assert len(review['long'])==24
assert {(a['mode'],a['window'],a['cost']) for a in review['long'] if not a['removed_gain']} == {
    ('Once','early','standard'),('Once','early','stress')}
review['summary'] = dict(pool_cases=len(review['paths']), unknown_cases=sum(a['terminal'] is None for a in review['paths']),
                       pool_rows=96,conversion_returns=912,long_accounts=24,long_balance_views=48,
                       daily_marks=sum(a['days'] for a in review['long']),sale_rows=sum(a['sales'] for a in review['long']),
                       budget_refusals=sum(a['rejected'] for a in review['long']))
target = here/('Records-'+tag+'.json')
payload = (json.dumps(review,indent=2,sort_keys=True)+'\n').encode('utf8')
if target.exists():
    assert payload == target.read_bytes()
else:
    target.write_bytes(payload)
print(review['summary'])
