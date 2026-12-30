"""Inspects sealed functions with invented prices and checks the emitted evidence."""
from challenge import HERE, PLAN, STAKE, CASES, sha, traces, rank, net
from pathlib import Path
from fractions import Fraction as F
import json
import math
import sys
import csv

assert sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and __debug__
root = HERE.parent
seal = json.loads((root/'Seal.json').read_bytes())
receipt = json.loads((root/'Receipt.json').read_bytes())
assert receipt['seal'] == sha(root/'Seal.json') and seal['files']['Plan.md'] == PLAN
for p, h in {**seal['files'], **receipt['output']}.items():
    assert sha(root/p) == h
sys.path.insert(0, str(root))
import study as s


class Prices:
    def __init__(self, vals):
        self.vals = vals
        self.seen = []

    def get(self, asset, hour):
        self.seen.append(hour)
        return self.vals.get(hour, (100, 95, 99))


signals = {k:list(map(float, reversed(v))) for k, v in traces().items()}
decision = s.choose(signals)
old = rank(traces())
assert (decision['laggard'], decision['peer'], decision['worst']) == (old['selected'], 'B', old['old_choice'])
assert decision['alternative']
trap = 126.48019999999998
assert math.floor(STAKE*(1/(122.7631/trap))*0.995**2) == 632401
older = [float(125 - i + i%2 * 0.5) for i in range(28)]
for prior, expect in [(trap, False), (126.4802, True)]:
    book = {'A': [122.7631, prior]+older, 'B': [prior, prior]+older,
            'C': [101, 100]+[100]*28, 'D': [101, 100]+[100]*28}
    verdict = s.choose(book)
    assert (verdict['state'] == 'signal') == expect
    assert (net(F(str(prior))/F('122.7631'), 'stress') > 0) == expect

fixtures = 0
for tag, fee in CASES.items():
    for row, status, raw in [({1:(100,85,90)},'stop', 85),
                              ({96:(80,75,85)},'gap_stop',80),
                              ({97:(105,75,85)},'timed',105)]:
        event = s.position(Prices(row), 'A', 1, 97, fee)
        assert event['status'] == status and event['net'] == net(F(raw,100),tag)
        assert event['paid'] == STAKE+fee[1] and event['recovered'] == event['paid'] + event['net']
        fixtures += 1
    for missing in range(1, 98):
        tape = Prices({missing:None})
        event = s.position(tape,'A',1,97,fee)
        assert max(tape.seen) == missing and 'net' not in event
        assert event['status'] == ('no_entry' if missing == 1 else 'missing_exit')
        fixtures += 1
    for missing in (1, 2, 97):
        slots = [(0,{'laggard':'A'}),(120,{'laggard':'B'})]
        result, rows = s.run_account(Prices({missing:None}), slots, 'laggard', fee)
        if missing == 1:
            assert result['sales'] == 1 and result['final'] == 8000000 + net(F(1),tag)
        else:
            assert result['final'] is None and result['cash_left'] == 8000000 - STAKE - fee[1]
            assert rows[1]['status'] == 'after_gap' and result['sales'] == 0
        fixtures += 1

def read_csv(name):
    with (root/name).open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))

rows = read_csv('Orders.csv')
choices = read_csv('Reviews.csv')
cases = json.loads((root/'Results.json').read_bytes())
assert len(rows) == receipt['active_rows'] and len(choices) == receipt['daily_rows']
assert len(cases) == receipt['scenarios'] and all(q['failed'] for q in cases)
priced = 0
for row in rows:
    if row['net']:
        assert int(row['net']) == net(F(row['sale'])/F(row['buy']),row['cost'])
        priced += 1
checks = []
for q in cases:
    if q['window'] != 'full' or q['cost'] != 'standard':
        continue
    sample = [x for x in rows if all(x[k] == q[k] for k in ('window','group','cost'))]
    pair = {role:{x['review']:x for x in sample if x['arm']==role and x['net']} for role in ['laggard','peer']}
    lag, peer = pair['laggard'], pair['peer']
    both = sorted(lag.keys() & peer.keys())
    negative = [t for t in both if int(peer[t]['net']) < int(lag[t]['net']) < 0]
    different = [t for t in both if lag[t]['sold'] != peer[t]['sold']]
    assert len(negative) == q['paired']['ahead_but_lost']
    assert len(different) == q['paired']['diff_exit']
    assert len(both) == q['paired']['matched']
    worst = min(negative, key=lambda t:int(lag[t]['net']), default=None)
    checks.append(dict(market=q['group'], paired=len(both), different_exits=len(different),
                       ahead_but_lost=len(negative), largest_loss_while_beating_peer=worst,
                       lag_loss=int(lag[worst]['net']) if worst else None,
                       peer_loss=int(peer[worst]['net']) if worst else None,
                       lag_symbol=lag[worst]['symbol'] if worst else None,
                       peer_symbol=peer[worst]['symbol'] if worst else None))
out=dict(seal_sha256=receipt['seal'], receipt_sha256=sha(root/'Receipt.json'),
         script_sha256=sha(Path(__file__)), synthetic_exit_and_gap_checks=fixtures,
         threshold_checks=2, alternate_ranking_checks=1, priced_rows=priced,
         active_rows=len(rows), review_rows=len(choices), failed_scenarios=len(cases),
         full_standard=checks)
data=json.dumps(out, sort_keys=True, indent=2)+'\n'
path=HERE/'Edges.json'
if path.exists():
    assert path.read_bytes() == data.encode()
else:
    path.write_bytes(data.encode())
print(data)
