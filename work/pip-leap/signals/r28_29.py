"""Reconcile published primary simulations, cross-quote coverage and route samples.

Run with Python -I -B. No app imports, extraction, downloads or price feed.
The ZIP members below are public CSVs distributed in the published research kit.
"""
import csv
import io
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from fractions import Fraction as F
from pathlib import Path
from zipfile import ZipFile

OUT = Path(__file__).resolve().parents[3] / 'outputs'
REPORT = OUT / 'Pip-Leap'
NAMES = {
    'mixed': ('architecture/results/Hypothetical-sales.csv','All-runs.csv'),
    'transfer': ('architecture/transfer/Transfer-sales.csv','Transfer-runs.csv')}


def csv_rows(raw):
    rows = list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
    assert rows and all(None not in x and None not in x.values() for x in rows)
    return rows


def public(name):
    return csv_rows((REPORT / name).read_bytes())


def index(rows, keys):
    result = {}
    for x in rows:
        k = tuple(x[name] for name in keys)
        assert all(k) and k not in result, k
        result[k] = x
    return result


def net(p, a, b):
    p = int(p)
    assert p > 0 and F(a) > 0 and F(b) > 0
    return int(p * F(b) * F(499,501) / F(a)) - p


def interval(x):
    # A low exit on the preceding bar is not a next-open exit at the same clock.
    return (x['asset'],x['entry_utc'],x['exit_utc'],x['reason']=='low')


def audit_sales(z, universe):
    path, summary = NAMES[universe]
    all_rows = [x for x in csv_rows(z.read(path)) if x['case']=='primary']
    rows = index(all_rows,('strategy','asset','entry_utc','exit_utc'))
    totals = index([x for x in public(summary) if x['case']=='primary'],('strategy',))
    detail = {}
    by_slot = defaultdict(list)
    for key,x in rows.items():
        assert datetime.fromisoformat(x['entry_utc']) == (
            datetime.fromisoformat(x['signal_close_utc'])+timedelta(hours=1))
        assert 0 < int(x['spent_micro']) <= 820000 and int(x['fixed_cost_micro'])==0
        assert net(x['spent_micro'],x['entry'],x['exit']) == int(x['net_micro']), key
        by_slot[interval(x)].append(x['strategy'])
    for (name,), total in totals.items():
        selected = [x for x in all_rows if x['strategy']==name]
        count = Counter(x['asset'] for x in selected)
        assert len(count)==int(total['symbols']) and len(selected)==int(total['sales'])
        assert sum(int(x['net_micro']) for x in selected)==F(total['net'])*1000000
        by_asset = {}
        for a in sorted(count):
            chosen = [x for x in selected if x['asset']==a]
            by_asset[a+'USDT'] = {
                'n':len(chosen), 'held_hours':sum(int(x['hours']) for x in chosen),
                'sum_net_micro':sum(int(x['net_micro']) for x in chosen)}
        detail[name] = dict(selections=len(selected),by_pair=by_asset,
                            share_sq_sum=round(sum(n*n for n in count.values())/len(selected)**2,6))
    return rows, dict(primary=len(rows), distinct_intervals=len(by_slot),
                      multiplicity=Counter(map(len,by_slot.values())), rules=detail)


def quote_pairing(transfers):
    pairs = index(public('Transfer-prices.csv'),('rule','asset','buy','sell'))
    assert pairs.keys()==transfers.keys()
    count = Counter()
    per_rule = defaultdict(Counter)
    unavailable = []
    for key,x in pairs.items():
        t = transfers[key]
        assert (x['amount_micro'],x['hourly_usdt_net_micro'],x['reason'])==(
            t['spent_micro'],t['net_micro'],t['reason'])
        k = x['rule']
        for quote in ('usdc','usdt'):
            a,b,pnl,state = (x[quote+'_'+suffix] for suffix in ('entry','exit','net_micro','status'))
            if state=='no_subhour':
                assert quote=='usdt' and x['asset']=='SOL' and not (a or b or pnl)
                continue
            expected = {(1,1):'priced',(1,0):'exit_missing',(0,1):'entry_missing',(0,0):'both_missing'}
            assert state==expected[bool(a),bool(b)]
            assert bool(pnl)==(state=='priced')
            if state=='priced':
                assert net(x['amount_micro'],a,b)==int(pnl), (key,quote)
        c,d = x['usdc_status']=='priced', x['usdt_status']=='priced'
        status = 'both' if c and d else 'usdc_only' if c else 'usdt_only' if d else 'neither'
        count[status] += 1
        per_rule[k][status] += 1
        if c and d:
            per_rule[k]['matched_usdc_net_micro'] += int(x['usdc_net_micro'])
            per_rule[k]['matched_usdt_net_micro'] += int(x['usdt_net_micro'])
        if not c and k=='C02':
            unavailable.append([*key,x['usdc_status']])
    return dict(joined=len(pairs), support=count, by_rule=per_rule,
                c02_missing=unavailable,
                usdc=Counter(x['usdc_status'] for x in pairs.values()),
                usdt=Counter(x['usdt_status'] for x in pairs.values()))


def crosswalk():
    with ZipFile(REPORT / 'Research-kit.zip') as z:
        m,mix = audit_sales(z,'mixed')
        t,transfer = audit_sales(z,'transfer')
    price = quote_pairing(t)
    mixed_bases = {x['asset'] for x in m.values()}
    transfer_bases = {x['asset'] for x in t.values()}
    assert mixed_bases & transfer_bases == {'SOL'}
    assert len(mixed_bases)==len(transfer_bases)==7
    overlap = {}
    for rule in mix['rules']:
        a = {x['signal_close_utc']:x['asset'] for x in m.values() if x['strategy']==rule}
        b = {x['signal_close_utc']:x['asset'] for x in t.values() if x['strategy']==rule}
        assert len(a)==mix['rules'][rule]['selections'] and len(b)==transfer['rules'][rule]['selections']
        common = a.keys() & b.keys()
        overlap[rule] = dict(same_selected_base_labels=sorted(set(a.values()) & set(b.values())),
                             both_selected_at_same_close=len(common),
                             same_asset_at_same_close=sum(a[i]==b[i] for i in common))
        if rule=='C02':
            overlap[rule]['joint_selection_clock_details'] = [
                dict(utc=i,mixed=a[i],transfer=b[i]) for i in sorted(common)]
    sample = list(index(csv_rows((OUT/'Pip-Quote-Sample.csv').read_bytes()),('sample_id',)).values())
    minima = public('Observed-minimums.csv')
    assert {x['market'] for x in minima}=={a+'USDT' for a in mixed_bases}
    assert all(F(x['min_order'])==5 and F(x['cap_usd'])==F(82,100) for x in minima)
    assert 'mint' not in next(iter(t.values())) and 'asset' not in sample[0]
    for x in sample:
        assert F(x['gap_pct'])==100*(1-F(x['reverse_quote_usdc'])/F(x['input_usdc']))
        assert all(x[k] in ('True','False') for k in (
            'veto','both_legs_using_scanned_pool','all_venues_permitted_by_pip',
            'order_transaction_returned','executed'))
    end = max(x['exit_utc'] for x in [*m.values(),*t.values()])
    assert end[:10] < min(x['sample_start_utc'][:10] for x in sample)
    assert all(F(x['input_usdc'])==25 for x in sample)
    route = dict(probes=len(sample), mints=len({x['mint'] for x in sample}),
                 pools=len({x['pool_scanned'] for x in sample}),
                 cycles=Counter(x['scan_cycle'] for x in sample),
                 batch_start=sorted({x['sample_start_utc'] for x in sample}),
                 yes=Counter(x['yes_votes'] for x in sample),
                 true_counts={k:sum(x[k]=='True' for x in sample) for k in (
                     'veto','both_legs_using_scanned_pool','all_venues_permitted_by_pip',
                     'order_transaction_returned','executed')},
                 nominal_input_usdc=25, latest_simulated_exit=end,
                 verified_mint_links=0, same_clock_tickets=0,
                 interpretation='Absent identifier bridge. Asset overlap unknown. No exact clock or size support.')
    return dict(mixed=mix, transfer=transfer, shared_by_rule=overlap, transfer_price_support=price,
                probes=route, minimums={x['market']:x['as_of_utc'] for x in minima})


if __name__=='__main__':
    print(json.dumps(crosswalk(),indent=2))
