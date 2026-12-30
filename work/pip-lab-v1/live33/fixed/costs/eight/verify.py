"""Read-only reproduction using the synthetic plans and no application imports."""
from fractions import Fraction as F
from hashlib import sha256
from math import ceil, floor
from pathlib import Path
from runpy import run_path
import json
import sys

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parents[2] / 'operator/trial02'
IDEAS = HERE.parents[1] / 'ideas/eight/lead'
FILES = ('Plan.md','Review.md','Handoffs.md','Owners.json','model.py','verify.py',
         'reversal/Source.md','reversal/lot.py','reversal/band.py',
         'critic/challenge.py','critic/holds.py','Result.json')
PINS = {
    'agents/trade.py': 'c15791f391a7998c796821523f381e0201c3b1361f05963ed600a21131c3298e',
    'agents/proof.py': '74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b',
    'live/admission.py': 'c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea',
    'live/exchange.py': 'a5c5816dcd0466f17b1d33ab13029d0101cb17cc0e48a3f11392259ad1dfde11',
    'live/session.py': '04a6460617d5530a12dcc7ee2c3ca9eb9528f19998dcc12725d205957d320ac6',
    'live/routes.py': '28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047',
    'data/route_preview.py': 'efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b',
    'live/watch.py': '571f91593a89279cd3f601a83a85d1792fe28c1b296d2880ef0ae5966e33e172',
}
SIZES = (400000, 600000, 800000)
RENT, FEE = 754475, 50000


def pack(value):
    return (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('ascii')


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(file):
    return run_path(str(HERE / (file + '.py')))


def sources():
    assert digest(HERE/'Plan.md') == '7b8f94d96ddc1ad318c327593e1631dcad68a3e80398b38e399a1b89d5d6a153'
    for file, pin in PINS.items():
        assert digest(TRIAL/file) == pin, file
    assert digest(IDEAS/'paper_plan.py') == '30ab2da76187e01fcb9b9994a3cf0c2431c4400ba71de6dcb6213d4b4eb69d51'
    assert digest(IDEAS/'Result.json') == '0eb588894d1e931b593b71b3873a391cf76a2ef4c8556be2dbf0c3c6626b1830'
    fixture = json.loads((IDEAS/'Result.json').read_bytes())
    assert fixture['synthetic'] is True and fixture['target_lamports'] == RENT
    assert fixture['usdc_usd'] == '1' and fixture['sol_usd'] == '60'
    return fixture['cases']


def initial_failure():
    # Keep the failed prototype checkable without another copy of the calculator.
    path = HERE/'model.py'
    old = path.read_bytes().replace(b'not pair.keys() <=', b'pair.keys() !=')
    old = old.replace(b"pair.get('sell_min')", b"pair['sell_min']")
    old = old.replace(b'len(pair) != 4 or ', b'')
    assert sha256(old).hexdigest() == '81de29db820b2de6c2a59add8984248f331c367cbaf3752ad06d11bcd09a5f7b'
    original = {'__file__': str(path)}
    exec(compile(old, 'failed original', 'exec'), original)
    try:
        load('critic/holds')['tests'](original['compare'])
    except ValueError as exc:
        assert str(exc) == 'Expected four bound quantities'
        return
    raise AssertionError('First integration failure was lost')


def reference(cases, m):
    out = {}
    for name, case in cases.items():
        plan = case['plans']['balance_no_pause/eight']
        assert (plan['equity_micro'], plan['cash_micro']) == (8000000, 7400000)
        assert (plan['minimum_raw'], plan['maximum_raw']) == (400000, 800000)
        assert plan['estimated_round_trip_ok'] is False
        p, g = plan['amount_raw'], plan['gas_micro']
        controls = case['entry_comparisons']
        assert (p, g) == (controls['input_raw'], controls['reference_gas_micro'])
        for key, deposit in (('sol_ceiling_no_setup', 0), ('sol_ceiling_one_deposit', RENT)):
            costs = m['money'](p, '60', '1', FEE, FEE, deposit, p)
            prior = controls[key]
            assert F(costs['entry_micro_usd']) == 1000000 * F(prior['debit_usd'])
            assert (costs['cap_62'], costs['cap_80']) == (prior['research_cap_ok'], prior['balance_cap_ok'])
        assert p + g == F(controls['fixed_allowance_no_setup']['debit_usd']) * 1000000
        out[name] = dict(plan_ok=False, p=p, reference_each_micro_usd=g,
                         reference_95=ceil(F(19,20)*p + 2*g), reference_restore=p + 2*g)
    assert [(v['p'],v['reference_each_micro_usd']) for v in out.values()] == [
        (400000,20000), (600000,20000), (800000,20000), (400000,30000)]
    return out


def synthetic(m, p, sol):
    pair = m['flat'](p)
    lot = m['size'](p, sol, '1', 2*RENT)
    upper = m['band'](p, RENT)['upper']
    unit = F(sol)/1000
    cash = []
    for deposit in (0, RENT, 2*RENT):
        args = (p, sol, '1', FEE, FEE, deposit)
        nominal = m['money'](*args, pair['sell_min'])
        check = m['compare'](*args, 2*RENT, pair)
        assert (check['status'] == 'conditional') == lot['same']
        assert check['restores'] is (False if lot['same'] else None)
        if lot['same']:
            assert check == nominal
        assert nominal['need_locked'] == ceil(p + (deposit + 2*FEE) * unit)
        assert nominal['need_returned'] == ceil(p + 2*FEE * unit)
        assert F(nominal['delta_locked_micro_usd']) + deposit*unit == F(nominal['delta_released_micro_usd'])
        cash.append(dict(deposit=deposit, cap_62=nominal['cap_62'], cap_80=nominal['cap_80'],
                         nominal_entry_micro_usd=nominal['entry_micro_usd'],
                         nominal_need_locked=nominal['need_locked'],
                         beyond_upper=nominal['need_locked'] > upper,
                         flat_restores=check['restores']))
    if sol == '60':
        assert p + RENT*unit > upper  # Even free network calls cannot restore a locked deposit.
    return dict(sol=sol, lot=lot, preview_status=check['status'],
                both_fees_micro_usd=str(2*FEE*unit), one_held_micro_usd=str(RENT*unit),
                nominal_need_if_released=nominal['need_returned'],
                nominal_network_95=ceil(F(19,20)*p + 2*FEE*unit),
                max_whole_deposit_at_upper=floor((upper-p)/unit)-2*FEE, cases=cash)


def misses(m):
    args = [600000, '60', '1', FEE, FEE, RENT, 2*RENT, m['flat'](600000)]
    holds = {}
    for i, reason in enumerate(('sol', 'rate', 'buy', 'sell', 'rent', 'reserve', 'pair'), 1):
        bad = list(args)
        bad[i] = None
        result = m['compare'](*bad)
        assert result['restores'] is None and result['need_locked'] is None
        holds[reason] = result['status']
    assert m['compare'](*args[:5], 2*RENT+1, *args[6:])['status'] == 'reserve_exceeded'
    assert m['compare'](600000, '79.21', *args[2:])['status'] == 'full_reserve_block'
    floor = m['money'](400000, '60', '0.9998', FEE, FEE, RENT, 400000)
    sized = m['size'](400000, '60', '0.9998', None)
    assert floor['floor_ok'] is False and sized['raw'] == 400081
    return dict(missing=holds, rate_stress=dict(rate='0.9998', entry=400000,
                usd_micro=399920, floor_ok=False, requires_new_raw=sized['raw']))


def build():
    cases = sources()
    initial_failure()
    m = load('model')
    counts = {src: load(src)['tests'](m[func]) for src, func in (
        ('reversal/lot','size'), ('reversal/band','band'),
        ('critic/challenge','money'), ('critic/holds','compare'))}
    assert list(counts.values()) == [34, 6, 140, 35]
    results = [dict(p=p, flat=m['flat'](p), bound_one_deposit=m['band'](p, RENT),
                    rates=[synthetic(m,p,sol) for sol in ('30','60','75')]) for p in SIZES]
    return dict(synthetic=True, live_authority=False, verified_trades=0, actual_profit=None,
                actual_fees=None, actual_deposit=None, eligibility=None,
                units='USDC millionths, lamports, exact USD millionths, dollars per SOL',
                assumptions=dict(usdc_usd='1', setup_per_account=RENT, provision=2*RENT,
                                 fee_each=FEE, exit_setup=0, credited_release=0, bps=75),
                plans=reference(cases,m), independent=counts, rows=results, controls=misses(m))


def release():
    return dict(synthetic=True, files={key:digest(HERE/key) for key in FILES})


if __name__ == '__main__':
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site and len(sys.argv) == 1):
        raise SystemExit('Use Python 3.12 -B -I -S verify.py')
    assert (HERE/'Release.json').read_bytes() == pack(release())
    assert (HERE/'Result.json').read_bytes() == pack(build())
    print('Verified 4 refused plans, 27 nominal cost comparisons and 215 independent checks. Zero trades.')
