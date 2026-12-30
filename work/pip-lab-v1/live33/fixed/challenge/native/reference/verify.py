"""Independent arithmetic only. No application imports, execution, or network."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
from math import ceil
from pathlib import Path
import json

FIXED = Path(__file__).resolve().parents[3]
TRIAL = FIXED / 'operator/trial02'
STUDY = FIXED / 'operator/study'
PINS = {
    'core/limits.py': '17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb',
    'core/models.py': 'b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a',
    'agents/trade.py': 'c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e',
    'agents/proof.py': '74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b',
    'data/select_preview.py': '355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12',
    'data/entry_quotes.py': '08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107',
    'data/cost_preview.py': '4b67a99259b8b4a5d9fce5b8523e3d994779994999386c8967b9a92081b851b5',
    'live/preflight.py': '378198276463217f85c3da4c6c73571315c527b7a03f27ab701c2058c1c66fe7',
    'live/admission.py': 'c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea',
    'live/book.py': '0d35292618d5a30d3de7cd9fa10b7f8e83935c589ce457b6f190cefecbab5d6b',
}


def pinned(path, digest):
    data = path.read_bytes()
    assert sha256(data).hexdigest() == digest, path.name
    return data


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    for name, digest in PINS.items():
        pinned(TRIAL/name, digest)
    pinned(FIXED/'routing/control/dispatcher.py',
           '0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9')
    pinned(STUDY/'release.py', '4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897')
    seals = json.loads(pinned(STUDY/'Seals.json',
                       'c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8'))
    plan, detail, obs = [json.loads(pinned(STUDY/'one'/n, seals[n]))
                         for n in ('Research.json', 'Detail.json', 'Observations.json')]
    sizing = plan['synthetic_sizing']
    assert sizing['reference_only'] and sizing['capital_exact'] == '8.00' and sizing['equity'] == 8
    assert sizing['cash'] == 7.4 and sizing['risk_mode'] == 'balance_no_pause'
    rows = {(c['position'], r['slot']): r for c in obs['cycles'] for r in c['rows']}
    assert len(rows) == len(detail['diagnostics']) == 36
    assert set(rows) == {(q['position'], q['slot']) for q in detail['diagnostics']}
    assert [(q['position'], q['slot']) for q in detail['requests'] if q['kind'] == 'entry'] == [
        key for key, row in rows.items() if row['attempt'] is not None]
    labels, assigned = Counter(), Counter()
    for q in detail['diagnostics']:
        row = rows[q['position'], q['slot']]
        amount = q['target_8']
        labels[amount] += 1
        if q['reason'] == 'assigned':
            assigned[amount] += 1
            assert row['attempt']['event'] == 'entry_refused'
            assert row['attempt']['amount'] == row['amount'] != amount
        else:
            assert row['attempt'] is None
    assert labels == {400000: 33, 600000: 3} and assigned == {400000: 2, 600000: 3}

    # All monetary arithmetic below uses millionths. Rates are dollars per USDC.
    capital = 8_000_000
    low, high = capital//20, capital//10
    targets = [low, capital*3//40, high]
    quote_sizes = [a for a in targets if 500_000 <= a <= 1_000_000 and a % 10000 == 0]
    assert quote_sizes == [600000, 800000]
    keep = F(95, 100)
    estimate = {}
    for slip_bps in (0, 10):
        both = (F(997, 1000) * (1-F(slip_bps, 10000)))**2
        def estimated(a):
            return (a-20000)*both-20000
        required = ceil(20000*(1+both)/(both-keep))
        assert estimated(required-1) < keep*(required-1) and estimated(required) >= keep*required
        assert all(estimated(a) < keep*a for a in targets)
        estimate[str(slip_bps)] = dict(min_micro=required, max_ticket_loss_pct=float(100*(1-estimated(high)/high)))
    assert [t['min_micro'] for t in estimate.values()] == [906183, 948086]

    thresholds = []
    for label in ('0.995', '1', '1.005'):
        rate = F(label)
        buy, sell = max(F(1), rate), min(F(1), rate)
        for a, gas in [(low, 30000), *((t, 20000) for t in targets)]:
            floors = []
            for needed in (keep, F(1)):
                target = needed*a*buy
                minimum = ceil((target+2*gas)/sell)
                assert (minimum-1)*sell-2*gas < target <= minimum*sell-2*gas
                floors.append(minimum)
            thresholds.append(dict(rate=label, ticket=a, gas_each=gas,
                                   min_95=floors[0], break_even=floors[1]))
    assert [q['min_95'] for q in thresholds if q['rate']=='1'] == [440000, 420000, 610000, 800000]

    # Physical constraints are independent of the quote arithmetic. No actual balances.
    fee, max_rent = 50000, 5000000
    limit_sol = F((high-low)*1000, fee+max_rent)
    assert F('79.20') < limit_sol < F('79.21') and ceil(low/F('.995')) == 402011
    unit = F(50, 1000)  # hypothetical $50/SOL in microdollars per lamport
    amount = 600000
    assert low+(fee+max_rent)*unit <= high < amount+(fee+max_rent)*unit
    full_reserve_size = int(high-(fee+max_rent)*unit)
    assert full_reserve_size == 547500
    # Par, entry and account size already in range. Cash is a separate raw-unit test.
    assert [amount <= cash for cash in (599999, 600000)] == [False, True]
    assert high+fee*unit > high
    gross = amount
    assert gross-2*fee*unit >= keep*amount
    net = min(amount, F(97, 100)*amount, gross)-fee*unit
    post_cost = 1_000_000+3*fee
    rent_limit = ceil((net/F(85, 100)-amount)/unit-fee)-1
    for rent, passes in ((rent_limit, True), (rent_limit+1, False)):
        cost = amount+(fee+rent)*unit
        assert 0 < rent <= max_rent and cost <= high
        assert [cash-fee-rent >= post_cost for cash in
                (post_cost+fee+rent-1, post_cost+fee+rent)] == [False, True]
        assert (net > F(85, 100)*cost) is passes
    assert rent_limit == 1585294
    return dict(targets=targets, control_amount_gate=quote_sizes, labels={str(k): v for k, v in labels.items()},
                assigned_labels={str(k): v for k, v in assigned.items()}, native_observations=0,
                estimate_by_slip_bps=estimate, reference_thresholds=thresholds,
                physical=dict(par_max_sol_usd=str(limit_sol), min_raw_at_0995=402011,
                              post_cost_lamports_first_lot=post_cost, full_reserve_size=full_reserve_size,
                              synthetic_sol_usd=50, synthetic_debit=amount, synthetic_gross=gross,
                              synthetic_fee_lamports=fee, largest_rent_lamports_for_stop=rent_limit))


if __name__ == '__main__':
    print(json.dumps(verify(), sort_keys=True))
