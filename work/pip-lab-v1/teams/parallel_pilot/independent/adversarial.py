"""Invented single changes to a known control. Production is exercised as a black box."""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from source_check import PILOT, check
from reference import reconstruct

T = 1800000000000
ROW = dict(mint='S123', pool='P123', quote='USDC', symbol='T123', ambiguous_symbol=False,
           tvl='111234', volume_24h='1401000', observation_ms=T-30000, received_ms=T-20000)
PROOF = dict(mint='S123', pool='P123', quote='USDC', verified_identity=True, all_costs=True,
             buy_ms=T-14000, buy_received_ms=T-12000, sell_ms=T-5000, sell_received_ms=T-1500,
             ticket_micro=620000, minimum_micro=12000, buy_depth_micro=700000, bought_units=500,
             sell_units=500, sell_depth_units=501, sale_micro=620000, buy_cost_micro=3100,
             sell_cost_micro=3100, locked_micro=0)


def packed(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':')).encode('ascii')


def encode(rows, proofs, now=T):
    snapshot = packed(dict(format='PIP250.1', mode='synthetic', decision_ms=now, rows=rows))
    attached = None if proofs is None else packed(dict(snapshot_sha256=sha256(snapshot).hexdigest(),
                                                       proofs=proofs))
    return snapshot, attached


def exercise(run):
    statuses = {}

    def observe(name, expected, rows=None, proofs=None, memory=None, now=T):
        inputs = encode([ROW] if rows is None else rows, proofs, now)
        a, b = [run(*inputs, memory, w) for w in (1, 3)]
        check(packed(a) == packed(b), f'{name} parallel disagreement')
        check(a['research_only'] and a['mode'] == 'synthetic' and a['realized_net_micro'] is None
              and a['approvals'] == a['orders'] == a['completed_sales'] == 0, 'unsafe output')
        actual = [r['pool'] for r in a['comparisons']]
        check(actual == expected, f'{name} comparisons expected {expected}, saw {actual}')
        statuses[name] = len(actual)
        return a

    def one(name, valid=False, row=None, proof=None):
        return observe(name, ['P123'] if valid else [], [ROW | (row or {})],
                       [PROOF | (proof or {})])

    control = one('exact_cost_limit', True)['comparisons'][0]
    check(control['margin_micro'] == -6200 and control['first_outlay_micro'] == 623100,
          'wrong margin or initial cash use')
    one('age_limits', True, dict(observation_ms=T-60000), dict(buy_ms=T-15000))
    locked = one('exact_first_outlay', True, proof=dict(locked_micro=176900))['comparisons'][0]
    check(locked['margin_micro'] == -6200 and locked['first_outlay_micro'] == 800000,
          'locked amount incorrectly expensed')
    zero = one('explicit_no_costs', True, proof=dict(buy_cost_micro=0, sell_cost_micro=0))
    check(zero['comparisons'][0]['margin_micro'] == 0, 'zero known expense')
    unknown = one('unavailable_cost', proof=dict(buy_cost_micro=None))
    check(unknown['audit'][0]['margin_micro'] is None, 'unknown expense became zero')
    one('boolean_depth', proof=dict(sell_depth_units=True))
    one('zero_quantity', proof=dict(bought_units=0, sell_units=0))
    one('unknown_sale', proof=dict(sale_micro=None))
    one('quote_at_cutoff', True, proof=dict(sell_received_ms=T))
    one('minimum_and_both_depths_equal', True, proof=dict(minimum_micro=620000,
                                                        buy_depth_micro=620000, sell_depth_units=500))
    for key, value in [('observation_ms', None), ('received_ms', None)]:
        one('no_' + key, row={key: value})
    for key in ('buy_ms', 'buy_received_ms', 'sell_ms', 'sell_received_ms'):
        one('no_' + key, proof={key: None})
    one('old_by_1ms', row=dict(observation_ms=T-60001))
    one('received_before_observation', row=dict(received_ms=T-30001))
    one('buy_too_early', row=dict(received_ms=T-13999))
    one('old_buy_by_1ms', proof=dict(buy_ms=T-15001))
    one('buy_received_before_buy', proof=dict(buy_received_ms=T-14001))
    one('sell_before_receipt', proof=dict(sell_ms=T-12001))
    one('sell_received_before_sale', proof=dict(sell_received_ms=T-5001))
    one('later_than_decision', proof=dict(sell_received_ms=T+1))
    for name, change in [
        ('unknown_identity', dict(verified_identity=False)),
        ('wrong_ticket', dict(ticket_micro=619999)),
        ('wrong_units', dict(sell_units=501)),
        ('too_large_minimum', dict(minimum_micro=620001)),
        ('insufficient_buy_depth', dict(buy_depth_micro=619999)),
        ('insufficient_sell_depth', dict(sell_depth_units=499)),
        ('missing_cost_attestation', dict(all_costs=False)),
        ('cost_above_limit_by_1', dict(sell_cost_micro=3101)),
        ('sale_below_limit_by_1', dict(sale_micro=619999)),
        ('outlay_above_limit_by_1', dict(locked_micro=176901)),
    ]:
        one(name, proof=change)
    one('wrong_denomination', row=dict(quote='WSOL'), proof=dict(quote='WSOL'))
    one('wrong_mint', proof=dict(mint='S891'))
    one('wrong_pool', proof=dict(pool='P891'))
    one('wrong_quote', proof=dict(quote='USDT'))
    absent = observe('no_quote', [])
    check(len(absent['queue']) == 1 and absent['queue'][0]['margin_micro'] is None,
          'missing proof must be visible')
    observe('duplicate_proofs', [], proofs=[PROOF, PROOF])
    observe('duplicate_pool', [], rows=[ROW, ROW], proofs=[PROOF])
    alternate = ROW | dict(pool='P456', tvl='999999')
    observe('prefer_evidence', ['P123'], rows=[alternate, ROW], proofs=[PROOF])
    observe('prefer_evidence_reverse', ['P123'], rows=[ROW, alternate], proofs=[PROOF])
    replay = observe('unchanged_evidence', [], memory=packed(absent['memory']))
    check(not replay['queue'], 'unchanged evidence reappeared')
    # A new quote for the old market observation, even on a new route, does not lift the hold.
    moved = observe('same_mint_route_switched', [], [alternate], [PROOF | dict(pool='P456')],
                    packed(absent['memory']))
    check(not moved['queue'], 'same observation bypassed hold using a route change')
    for dt in (299999, 300000):
        dated = alternate | {k: alternate[k] + dt for k in ('observation_ms', 'received_ms')}
        proof = PROOF | dict(pool='P456') | {k: v + dt for k, v in PROOF.items() if k.endswith('_ms')}
        switched = observe('new_route_plus_' + str(dt), ['P456'] if dt >= 300000 else [],
                           [dated], [proof], packed(absent['memory']), T+dt)
        check(not switched['queue'], 'cooldown hold became a request')
    # The final mint is unselected. No nomination cooldown can mask this watermark test.
    candidates = [ROW | dict(mint=f'S{i}', pool=f'P{i}', symbol=f'T{i}', observation_ms=None)
                  for i in (100, 101, 102, 103, 123)]
    untimed = observe('untimed_control', [], candidates)
    check(len(untimed['queue']) == 4 and all(r['pool'] != 'P123' for r in untimed['queue']),
          'untimed test requires an unselected mint')
    for delta in (0, 1):
        anchored = observe('prior_cutoff_plus_' + str(delta), ['P123'] if delta else [],
                           [ROW | dict(observation_ms=T+delta, received_ms=T+1)],
                           [PROOF | dict(buy_ms=T+2, buy_received_ms=T+3, sell_ms=T+4,
                                         sell_received_ms=T+5)], packed(untimed['memory']), T+6)
        check(not anchored['queue'], 'unexpected request after an untimed observation')
    return statuses


def check_rankings(run):
    """Compare a full pairwise reconstruction to truncated lane choices under skew and ties."""
    cases = {}
    for name, quotes in [('one_quote', ['USDC']),
                         ('uneven', ['WSOL']*12 + ['USDT', 'USDC']),
                         ('three_quotes', ['WSOL', 'USDT', 'USDC'])]:
        rows = [
            ROW | dict(mint=f'S{900+i}', pool=f'P{900+i}', symbol=f'T{900+i}',
                       quote=quotes[i % len(quotes)], tvl=str(10000 + (i % 5) * 5000),
                       volume_24h=str(1000 + (i % 7) * 8000)) for i in range(42)
        ]
        expected = reconstruct(rows)['requests']
        pairs = [(r['lane'], rows[r['source_rank']-1]['pool']) for r in expected]
        for order in (rows, list(reversed(rows)), rows[::2]+rows[1::2]):
            raw, _ = encode(order, None)
            for workers in (1, 3):
                result = run(raw, None, None, workers)
                found = [(r['lane'], r['pool']) for r in result['queue']]
                check(found == pairs and result['comparisons'] == [], name + ' merge failed')
        cases[name] = {'requests': len(pairs), 'orderings': 3, 'worker_settings': [1, 3]}
    return cases


def invalid_inputs(run):
    base, attached = encode([ROW], [PROOF])
    memory = packed(run(base)['memory'])
    old, _ = encode([ROW], None, T-1)
    calls = {
        'changed_bytes': (base + b' ', attached, None),
        'time_reversal': (old, None, memory),
        'duplicate_key': (base.replace(b'"rows":', b'"rows":[],"rows":'), None, None),
        'new_field': (base.replace(b'"rows":', b'"other":true,"rows":'), None, None),
        'wrong_source': (base.replace(b'"synthetic"', b'"observed"'), None, None),
    }
    for name, args in calls.items():
        try:
            run(*args)
        except ValueError:
            continue
        raise AssertionError(name + ' incorrectly accepted')
    return list(calls)


def suite(run):
    return dict(comparison_count_per_case=exercise(run), rankings=check_rankings(run),
                rejected_envelopes=invalid_inputs(run))


if __name__ == '__main__':
    sys.path.insert(0, str(PILOT))
    from pilot import run
    print(json.dumps(suite(run), indent=2, sort_keys=True))
