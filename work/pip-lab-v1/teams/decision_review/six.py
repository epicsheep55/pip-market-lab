"""PIP-183. Local evidence only. Never import the application or the data collector."""
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
import csv
import json
import re
import sys

here = Path(__file__).resolve().parent
root = here.parents[1]
market = root / 'next_six'
peer = root / 'teams/next_six_verify'
lab = root / 'decision_lab'
first = '016c8e4d2d5c'
candidate = sys.argv[1] if len(sys.argv) > 1 else 'b7faa0ab6250'
assert re.fullmatch('[0-9a-f]{12}', candidate)
assert __debug__


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def load(p):
    return json.loads(p.read_bytes())


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()


def usd4(v):
    return ('−' if v < 0 else '') + f'$'+format(abs(Decimal(v))/1_000_000, '.4f')


def preview(key):
    p = lab / ('Lab-' + key + '.html')
    meta = load(lab / ('Inputs-' + key + '.json'))
    assert digest(p) == meta['page'] and digest(p).startswith(key)
    src = p.read_text(encoding='utf-8')
    prefix, body = src.split('const D=', 1)
    data, n = json.JSONDecoder().raw_decode(body)
    stripped = re.sub(r'script-src .sha256-[A-Za-z0-9+/=]+.', 'HASH', prefix + body[n:])
    # Exclude only the third section and its own functions. Preserve all shared logic.
    stripped = re.sub(r'<section id="rounds".*?</section>', '', stripped, flags=re.S)
    stripped = re.sub(r'function initRound\(\).*?(?=function signedCents\()', '', stripped, flags=re.S)
    return data, stripped, src, meta


baseline, common, _, base_meta = preview('098fcc40fb51')
assert base_meta['page'] == '098fcc40fb5176c313a39f92c5d853b1d43914cf2bf610c2d04a39dfcfbdb2f8'
stage, _, original, _ = preview(first)
page, rest, src, meta = preview(candidate)
assert rest == common, 'Markup, styles or script changed outside the third section'
assert page == stage and page.keys() == baseline.keys()
assert [k for k in page if page[k] != baseline[k]] == ['rounds']
relevant = {k: v for k, v in meta['inputs'].items() if k.startswith(('next_six/', 'teams/next_six_verify/'))}
assert len(relevant) >= 10 and all(digest(root / k) == v for k, v in relevant.items())

match = load(market / 'Match.json')
assert digest(market / 'Match.json') == 'bd75b116f051daeb257ad2b2fef06df1472004457e02e3a189482751d7c0c432'
assert match['designs'] == [digest(market / 'Code.json'), digest(peer / 'Freeze.json')]
assert not match['time_flags'] and not match['comparison']['complete']
assert match['operator'] == digest(market / 'Results.json')
assert match['independent'] == digest(peer / 'Receipt.json')
assert match['controls'] == digest(market / 'JointControls.json')
assert load(market / 'Code.json')['Freeze.json'] == digest(market / 'Freeze.json')
assert all(digest(peer / k) == v for k, v in load(peer / 'Receipt.json')['sha256'].items())
start = int(datetime(2026, 12, 28, 20, tzinfo=timezone.utc).timestamp() * 1000)
end = start + 141 * 60_000 - 1
for frozen in [load(d / 'Freeze.json') for d in (market, peer)]:
    assert frozen['plan'] == digest(market / 'Plan.md')
    assert not frozen['market_data_requested']
    assert datetime.fromisoformat(frozen['frozen_utc']).timestamp() * 1000 < start

request = load(market / 'Received.json')
result = load(market / 'Results.json')
second = load(peer / 'Summary.json')
assert result['requests'] == digest(market / 'Received.json')
assert request['open']['first'] == start and request['open']['last'] == end
names = 'ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP SOL'.split()
assert [row['name'] for row in request['records']] == names == request['open']['names']
absent, kept, times = [], {}, []
for record in request['records']:
    coin = record['name']
    assert record['query'] == dict(symbol=coin+'USDT', startTime=start, endTime=end, limit=141, interval='1m')
    observed, = record['observed']
    assert observed['count'] == 141 and observed['condition'] == record['status']
    assert start+146*60_000 <= observed['sent'] <= observed['then'] < start+175*60_000
    times.append((observed['sent'], observed['then']))
    f = market / 'prices' / (coin + '.csv')
    if record['status'] == 'invalid':
        assert not f.exists() and coin not in result['sources']
        absent.append(coin)
        continue
    assert record['status'] == 'accepted' and digest(f) == result['sources'][coin]
    with f.open(encoding='utf-8', newline='') as fp:
        bars = list(csv.DictReader(fp))
    assert len(bars) == 141
    for i, bar in enumerate(bars):
        assert int(bar['open_ms']) == start + i*60_000
        assert int(bar['close_ms']) == start + (i+1)*60_000 - 1
        assert int(bar['trades']) > 0 and Decimal(bar['volume']) > 0
        o, h, l, c = [Decimal(bar[k]) for k in ('open','high','low','close')]
        assert 0 < l <= min(o,c) <= max(o,c) <= h
    kept[coin] = len(bars)
    if coin == 'SOL':
        buy, sell = (Fraction(bars[i]['open']) for i in (21, 140))
assert (buy, sell) == (Fraction(5949, 100), Fraction(5934, 100))
assert set(kept) == set(result['sources']) and len(kept) == 10
assert absent == ['ATOM', 'ETC', 'XLM'] == second['missing_primary']
assert result['missing'] == dict.fromkeys(absent, 'invalid') and not result['primary_available']
assert match['comparison']['primary_missing'] == len(absent)
assert set(result['files']) == {'Windows.csv', 'Upper.csv', 'Sales.csv'}
assert all(not (market / k).read_bytes() and digest(market / k) == v for k,v in result['files'].items())
assert second['decisions'] == [] and second['unknown_decision_count'] == 6
assert second['known_decision_count'] == 0 and second['unknown_upper_bounds'] == 72
assert second['eligible_windows'] is None and second['skipped_breadth_windows'] is None

cash, principal = 8_000_000, 620_000
gross = int(principal * sell / buy)
fees = [('low','Low',10,310), ('standard','Standard',20,3100), ('stress','Higher',50,6200)]
values = {}
expected = [['Costs', 'Change', 'Balance']]
for key, label, bps, fixed in fees:
    control = second['reports'][key]
    for method in ('Separate', 'Joint', 'Fixed', 'Hold'):
        assert control[method]['status'] == 'unknown' and control[method]['missing'] == absent
        assert all(control[method][k] is None for k in ('ending_cash','sales','net','unknown_exits'))
    assert control['Cash']['ending_cash'] == cash and control['Cash']['sales'] == control['Cash']['net'] == 0
    credit = int(principal * sell / buy * (1 - Fraction(bps, 10_000)) ** 2)
    net = credit - principal - 2*fixed
    sol = control['SOL']
    assert sol['sales'] == sol['losses'] == 1 and sol['exit_types'] == {'hold': 1}
    assert sol['best_sale']['entry'] == 21 and sol['best_sale']['exit'] == 140
    checks = dict(credits=credit, debits=principal+2*fixed, net=net, ending_cash=cash+net,
                  gross_change=gross-principal, costs=gross-principal-net)
    assert all(sol[k] == v for k, v in checks.items())
    values[key] = dict(bps_each=bps, fixed_each=fixed, **checks)
    expected.append([label, usd4(net), usd4(cash+net)])
assert page['rounds'] == dict(available=False, missing=absent, known=len(kept)-1,
                              sol={k: v['ending_cash'] for k,v in values.items()})
details = re.search(r'<section id="rounds".*?</section>', src, flags=re.S)[0]
old_details = re.search(r'<section id="rounds".*?</section>', original, flags=re.S)[0]
assert original.replace(old_details, '') == src.replace(details, '')
copy_checks = {'no_reference_to_absent_cells': 'green cell' not in details.lower(),
               'each_buy_and_sale': 'Each buy and sale' in details and all(
                   f'{bps/100:.2f}% plus ' + '$' + str(Decimal(fixed)/1_000_000) in details for _,_,bps,fixed in fees)}
if candidate != first:
    assert all(copy_checks.values())
out = dict(preview_sha256=meta['page'], checker_sha256=digest(Path(__file__)), seal=match,
           data_sources=relevant, request_sha256=result['requests'], series_sha256=result['sources'],
           source_interval_utc=[iso(start),iso(end)], observed_utc=[iso(min(times)[0]),iso(max(times)[1])],
           validated_minutes=kept, primary_accepted=len(kept)-1, invalid_no_cause_recorded=absent,
           unknown_utc=[iso(start+i*60_000) for i in range(20,121,20)], unknown_bounds=72,
           unknown_per_cost=['Separate','Joint','Fixed','Hold'], sol_entries=1,
           holding_utc=[iso(start+i*60_000) for i in (21,140)], opens_exact_usd=['59.49','59.34'],
           dollars_unit='microdollars except quoted SOL prices and expected display', cash=cash, principal=principal,
           sol=values, table=expected, copy_checks=copy_checks, compare_baseline=base_meta['page'],
           unchanged=['pool','conversions','long','filters','shared markup, CSS, scripts'],
           identical_to_initial_outside_third_section=True, passed_evidence_checks=True)
target = here / ('Six-data-' + candidate + '.json')
data = (json.dumps(out, ensure_ascii=False, indent=2) + '\n').encode()
if target.exists():
    assert target.read_bytes() == data
else:
    with target.open('xb') as f:
        f.write(data)
print(target.name, digest(target), copy_checks)
