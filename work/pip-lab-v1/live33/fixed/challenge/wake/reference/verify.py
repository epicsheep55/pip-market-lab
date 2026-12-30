"""Static comparison and independent timing model. Never execute staged code."""
from hashlib import sha256
from itertools import product
from pathlib import Path
import ast
import json

ROOT = Path(__file__).resolve().parents[3] / 'operator'
NS, GAP, CAP = 1_000_000_000, 2_100_000_000, 16_000_000
CODE, TEST = 'data/entry_quotes.py', 'tests/test_reference_wake.py'


def sources(name, expected):
    root = ROOT/name
    files = {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
             for p in root.rglob('*.py')}
    assert sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest() == expected
    return files


def model(wakes, *, due=GAP, limit=20*NS, tick=15_625_000, revised=True, cooldown=0):
    """Monotone measured wake instants in ns. Delays in half-ns preserve odd margins."""
    now = 0
    delays = []
    def wait(half_ns):
        nonlocal now
        assert half_ns > 0 and wakes[len(delays)] >= now
        now = wakes[len(delays)]
        delays.append(half_ns)

    if due > 0:
        wait(2*due)
        if now < due:
            if revised and due >= limit:
                return delays, 'deadline'
            first = now
            wait(2*(due-now))
            if revised and first < now < due:
                wait(2*(due-now) + min(2*tick, 2*CAP, limit-due))
    # Assume instant successful proof and a valid pair. A pass means just this time gate.
    if now >= limit:
        return delays, 'deadline'
    if revised and now < cooldown:
        return delays, 'cooldown'
    return delays, 'early' if now < due else 'open'


def verify():
    if not __debug__:
        raise RuntimeError('Assertions required')
    old = sources('trial03', '100aace7e4dc324afcc48a7bb44f52db91a1d1d0598a0a780bfdae80b2af608f')
    new = sources('trial04', '28ccc0a3548dc6d27c5dfdbda4592303e8dcdb88bf25361640358693833348a1')
    changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
    assert changed == [CODE, TEST] and old.keys() == new.keys()-{TEST}
    def unchanged(name):
        tree = ast.parse((ROOT/name/CODE).read_bytes())
        tree.body = [n for n in tree.body if getattr(n,'name',None) != '_leg']
        return ast.dump(tree)
    assert unchanged('trial03') == unchanged('trial04')
    tests = [fn.name for fn in ast.walk(ast.parse((ROOT/'trial04'/TEST).read_bytes()))
             if isinstance(fn, ast.AsyncFunctionDef) and fn.name.startswith('test_')]
    assert len(tests) == 7
    assert model((), due=0) == ([], 'open')  # cold monotonic origin, nothing outstanding
    assert model((0, 0)) == ([2*GAP, 2*GAP], 'early')
    assert model((GAP,)) == ([2*GAP], 'open')
    assert model((GAP-1, GAP)) == ([2*GAP, 2], 'open')
    assert model((GAP-1, GAP-1)) == ([2*GAP, 2], 'early')
    assert model((GAP,), cooldown=GAP+1)[1] == 'cooldown'
    assert model((GAP,), cooldown=GAP)[1] == 'open'
    assert model((0,), limit=GAP)[1] == 'deadline'
    assert model((GAP,), limit=GAP-1) == ([2*GAP], 'deadline')
    progress = (GAP-6000000, GAP-2000000)
    assert model(progress, revised=False)[1] == 'early'
    assert model((*progress, GAP+15625000)) == ([2*GAP, 12000000, 35250000], 'open')
    assert model((*progress, GAP-1))[1] == 'early'
    # Nominal padding is not an upper bound on a late scheduler or proof callback.
    late = GAP+100_000_000
    assert model((*progress, late))[1] == 'open'
    assert model((*progress, late), limit=late)[1] == 'deadline'
    assert model((*progress, late), limit=late-1)[1] == 'deadline'
    assert model((*progress, late), limit=late+1)[1] == 'open'

    cases = 0
    for (a,b), tick, room in product([(0,1), (GAP-2,GAP-1), progress],
                                    [1, 15_625_000, CAP, NS],
                                    [1, 2, 3, 4000000, 2*CAP-1, 2*CAP, 2*CAP+1, NS]):
        for third in (GAP-1, GAP, GAP+room-1, GAP+room, GAP+room+1):
            delays, result = model((a,b,third), limit=GAP+room, tick=tick)
            pad2 = delays[-1] - 2*(GAP-b)
            assert len(delays) == 3 and pad2 == min(2*CAP, 2*tick, room)
            assert 2*GAP < 2*b + delays[-1] < 2*(GAP+room)
            assert result == ('early' if third < GAP else 'open' if third < GAP+room else 'deadline')
            cases += 1
    # Pointwise binary64 comparisons at two different clock origins, independent of the OS.
    origin = 2**23
    assert (GAP-1)/NS < 2.1
    early_float = (origin*NS+GAP-1)/NS
    assert early_float == origin + 2.1
    due = origin + 2.1
    latest = (origin*NS+GAP+1)/NS
    second = due-.002
    delay = due-second+min(.016, (latest-due)/2)
    assert due < latest and second+delay == latest
    return dict(python_counts=[len(old),len(new)], changed=changed, focused_tests=len(tests),
                boundary_cases=cases, max_sleeps=3, max_padding_ns=CAP,
                cold_waits=0, frozen_waits=2, progress_waits_ns=[GAP,6000000,17625000],
                late_open_ns=late, early_one_ns_rejected_at_zero=True,
                binary64_alias_origin_s=origin, binary64_early_sample_s=early_float,
                rounded_wake_equals_deadline=True)


if __name__ == '__main__':
    print(json.dumps(verify(),sort_keys=True))
