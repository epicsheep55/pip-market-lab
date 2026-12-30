"""Read only. Python 3.12 -B -I -S live33/execution_gate/verify.py"""
import json
from pathlib import Path
import runpy

BASE = Path(__file__).resolve().parent


def check():
    if not __debug__:
        raise RuntimeError("Checks require assertions")
    gate = runpy.run_path(str(BASE / 'gate.py'))
    pair = gate['test_pair']
    kit = {}
    for script, expected in (
        ('stop_gap/audit', '075f3c0cfd6af520224ca0a3bc61df519bdf3b987d3ad061d941d793b23ba6da'),
        ('critic/audit', '593a30f7bbd5cd326ffea59c62956f4409217714ad2d7638d8803458e6f1c701'),
        ('stop_gap/floor', '870899bf29f84fac67d3f978344965037b15b2de58ca3dc4049987d496a1f4dc'),
        ('critic/gas', '980fb6bff670441cb37b021cd195810dd119cf01f82f32c00a4eec93ad28f8ad')):
        path = gate['pinned'](BASE / (script + '.py'), expected)
        kit[script] = runpy.run_path(str(path))['check']()
    slip = kit['stop_gap/audit']
    proof = kit['critic/audit']
    limits = kit['stop_gap/floor']
    gas = kit['critic/gas']
    controls, checks = {}, 0
    for ticket, hurdle in [(500000, 515000), (820000, 819000)]:
        control = {}
        for b in (0, 6, 7, 74):
            low, high = [pair(ticket, b, up=up) for up in (False, True)]
            checks += 2
            buy, allowed, _ = slip['synthetic_examples'][str(ticket)][str(b)]
            assert low['sale_input'] == high['sale_input'] == buy
            assert sorted({low['sale_min'], high['sale_min']}) == allowed
            assert low['par_target'] == high['par_target'] == hurdle
            assert low['route_ok'] == high['route_ok'] == (ticket == 820000 and b <= 6)
            if ticket == 820000:
                assert proof['control_82_by_reported_bps'][str(b)][2] == low['sale_min']
            control[str(b)] = dict(buy_minimum=buy, sale_minima=allowed, route_ok=low['route_ok'], macro=low['macro'])
        controls[str(ticket)] = control
        for name in ('74_floor', '74_ceiling', 'zero_erosion'):
            bound = gas['rows'][str(ticket)][name]
            limit = bound['last_SOL_usd']
            for mark, rate, ok in ((limit, None, True), (limit + .01, None, False),
                                   (limit, .995, False), (limit, 1.005, False)):
                row = pair(ticket, 0 if name == 'zero_erosion' else 74,
                           up=name != '74_floor', watch=False, mark=mark, usdc=rate)
                checks += 1
                assert row['sale_min'] == bound['minimum'] and row['route_ok'] == ok
    up = pair(500000, 74, 518839)
    down = pair(500000, 74, 518838)
    alternate = pair(500000, 74, 518839, up=False)
    floor = pair(500000, 74, 518840, up=False)
    adverse = pair(500000, 0, adverse=True)
    marked = pair(500000, 74, watch=False)
    checks += 6
    assert up['macro'] == floor['macro'] == limits['fixed_1000_watch']['macro'] == 'YES'
    assert down['macro'] == alternate['macro'] == adverse['macro'] == 'NO'
    assert down['sale_min'] == alternate['sale_min'] == 514999
    assert up['sale_min'] == floor['sale_min'] == proof['asynchronous_50']['sale_minimum'] == 515000
    assert not up['cost_estimator_ok'] and adverse['par_target'] == 535000
    assert marked['gas_each'] == 6000 and marked['macro'] == 'YES'
    assert limits['fixed_1000_watch']['max_yes'] == 9 < limits['threshold']
    return dict(task='PIP-332', synthetic=True, real_observations=0, authorization=False,
                paired_cases=checks, common_spot=controls,
                favorable_50=dict(ceil_pass=up, ceil_fail=down, floor_fail=alternate, floor_pass=floor),
                adverse_50=adverse, marked_120=marked, independent=kit)


if __name__ == '__main__':
    out = json.loads(json.dumps(check()))
    assert out == json.loads((BASE / 'Result.json').read_text(encoding='utf-8'))
    print('Verified', out['paired_cases'], 'synthetic pairs. No market observations or authority.')
