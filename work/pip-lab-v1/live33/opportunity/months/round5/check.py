"""A finite set of deterministic snapshots. No timers, services or application imports."""
import hashlib
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / 'round4'


def require(test, name):
    if not test:
        raise ValueError('PIP-466 quiet-window mismatch: ' + name)


def build():
    require(sys.version_info[:2] == (3, 12), 'Python 3.12')
    # Reuse only the source-fragment loader. No prior experiment or check is invoked.
    loader = PREVIOUS / 'check.py'
    ops, hashes = runpy.run_path(str(loader))['load']()
    old = json.loads((PREVIOUS / 'Counts.json').read_text(encoding='utf-8'))
    require(hashes == old['source_ast_sha256'], 'source fragments')
    choose, update = ops['_context_ids'], ops['_update_quiet']
    baseline = tuple(f'b{i}' for i in range(30))
    target = baseline[-1]
    extra = 'extra'
    # One unfilled addition suffices to create pressure on the last baseline ID.
    ctx = SimpleNamespace(baseline=baseline, leads=baseline[:-1] + (extra,))
    start = 10_000

    def observed(offset, busy=True, same=True):
        return SimpleNamespace(source='live', mint=target if same else 'different',
                               pair='same', observed_at=start+offset,
                               buys_5m=15 if busy else 3, sells_5m=10 if busy else 2,
                               volume_5m=2000 if busy else 200)

    origin = observed(0, busy=False)
    first = update({}, ctx, {target: origin}, start)
    require(first == {target: start}, 'first quiet timestamp')
    require(not update({}, ctx, {target: observed(-121, busy=False)}, start), 'stale first snapshot')
    require(update({}, ctx, {target: observed(-120, busy=False)}, start) == {target: start-120},
            'oldest current snapshot')
    boundary = {}
    for age in (299, 300, 301):
        candidate_ids = choose(ctx, set(), first, start+age)
        after = update(first, ctx, {}, start+age)
        boundary[str(age)] = [int(target in candidate_ids), int(target in after)]
        require(boundary[str(age)] == ([0, 1] if age <= 300 else [1, 0]), 'age boundary')

    def run(name, before, external):
        quiet = before.copy()
        attempts = []
        for age in range(60, 541, 60):
            covered = age in external
            ids = choose(ctx, {target} if covered else set(), quiet, start+age)
            require(len(ids) == len(set(ids)) == 30 and (extra in ids) != (target in ids), 'batch size')
            require(not (covered and target in ids), 'duplicate retrieval')
            if target in ids:
                # Stop at the first context opportunity. Do not manufacture a quote.
                return dict(first_context_s=age, earlier_context_omissions=len(attempts),
                            quiet_stamp_after_earlier_scans=attempts)
            response = external.get(age)
            quiet = update(quiet, ctx, {} if response is None else {target: response}, start+age)
            attempts.append(quiet[target]-start if target in quiet else None)
        raise ValueError(name + ' omitted throughout bounded fixture')

    cases = {
        'context_only': (first, {}, 360, [0, 0, 0, 0, 0]),
        'outside_lookup_missing': (first, {180: None}, 360, [0, 0, 0, 0, 0]),
        'outside_same_snapshot_replayed': (first, {60: origin, 120: origin, 180: origin}, 360, [0, 0, 0, 0, 0]),
        'outside_active_age_121': (first, {180: observed(59)}, 360, [0, 0, 0, 0, 0]),
        'outside_active_age_120': (first, {180: observed(60)}, 240, [0, 0, None]),
        'outside_wrong_mint': (first, {120: observed(120, same=False)}, 360, [0, 0, 0, 0, 0]),
        'outside_fresh_activity': (first, {120: observed(120)}, 180, [0, None]),
        'outside_new_quiet': (first, {120: observed(120, busy=False)}, 480, [0, 120, 120, 120, 120, 120, 120]),
        'initial_quiet_already_120s_old': ({target: start-120}, {}, 240, [-120, -120, -120]),
    }
    actual = {}
    for name, (before, external, first_time, expected) in cases.items():
        result = run(name, before, external)
        require(result['first_context_s'] == first_time and result['quiet_stamp_after_earlier_scans'] == expected, name)
        actual[name] = result
    return dict(synthetic=True, seconds_per_scan=60, fresh_sales=0,
                boundary_columns=['selected_by_context', 'quiet_retained_after_missing_read'],
                age_seconds=boundary, cases=actual, source_ast_sha256=hashes,
                loader_sha256=hashlib.sha256(loader.read_bytes()).hexdigest())


def serialized():
    return json.dumps(build(), indent=2, allow_nan=False) + '\n'


if __name__ == '__main__':
    require(serialized() == (HERE / 'Counts.json').read_text(encoding='utf-8'), 'Counts.json')
    print('PIP-466 verified nine finite quiet-history paths and ages 299, 300 and 301.')
