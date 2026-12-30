"""Offline finite-list challenge. Never import or execute the collector."""
import ast
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / 'operator' / 'coverage'
PINS = {
    'measure.py': 'b3d88699a11332a717ecf1daac963f1d25af6b5d71a1fc8dd27950543af80181',
    'allocation.py': 'd2d62f33e7cf57c0fefaa1fa86dff97ac573dc01d9067a7668674f7bc80562d3',
    'Hypothesis.md': 'e1f0b8b51d725f7b5c0f0b674c82d0c6dee04fcc0b72b2d51ebd777eb3527eeb',
}


def row(coin, **changes):
    return dict(coin=coin, pool=coin, tier=1, canonical=True, direct=False,
                ready=False, surge=False, valid=True) | changes


def sample(lists, last=3):
    # The two lower slots have equal quality. Choose the first new name on the last slot.
    used, events = set(), []
    for p in range(1, 13):
        extras = lists[p-2] if 2 <= p <= 4 else ()
        base = [1, 2, 3 if p <= 4 else last]
        possible = [n for n in extras if n not in used]
        chosen = [1, 2, possible[0]] if possible else base.copy()
        used.update(chosen)
        events.append(dict(position=p, state='selected', rows=list(map(row, [*base, *extras])),
                           baseline=base, chosen=chosen, edges=2*len(possible)))
    return events


def verify():
    if not __debug__:
        raise RuntimeError('Use Python without optimization')
    sources = {file: (ROOT/file).read_bytes() for file in PINS}
    assert {file: sha256(body).hexdigest() for file, body in sources.items()} == PINS
    tree = ast.parse(sources['allocation.py'])
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    ns = {'Counter': Counter}
    exec(compile(tree, 'allocation.py', 'exec'), ns)
    evaluate, decide = ns['evaluate'], ns['decide']

    # Exhaust possible one-per-screen choices independently, including a skipped choice.
    menus = [(), (4,), (5,), (4, 5), (5, 4), (4, 5, 6)]
    stats = Counter()
    for lists in product(menus, repeat=3):
        for last in (3, 4, 5):
            seq = sample(lists, last)
            out = evaluate(seq)
            old = {n for event in seq for n in event['baseline']}
            got = {n for event in seq for n in event['chosen']}
            best = max(len(set(picks) - old - {0})
                       for picks in product(*[(0, *x) for x in lists]))
            assert old <= got and out['control_lost'] == 0 and out['slots'] == 36
            assert out['control'] == len(old) and out['rotated'] == len(got)
            assert out['additional'] == len(got-old) <= best == out['upper']
            assert out['replacements'] == out['only_earlier'] + len(got-old)
            stats['cases'] += 1
            stats['below_bound'] += int(len(got-old) < best)
            stats['miss_two'] += int(len(got-old) < 2 <= best)

    def summary(lists, last=3):
        result = evaluate(sample(lists, last))
        return [result[k] for k in ('replacements', 'only_earlier', 'additional', 'upper')]

    forward = summary(((4, 5), (4,), ()))
    reverse = summary(((5, 4), (4,), ()))
    earlier = summary(((4,), (), ()), 4)
    assert (forward, reverse, earlier) == ([1, 0, 1, 2], [2, 0, 2, 2], [1, 1, 0, 0])

    def trial(second, extras, protect=(), old=(1, 2, 3), alt=(1, 2, 3)):
        return decide([row(1), second, row(3, ready=True), *extras], [1, 2, 3], set(old), set(alt), set(protect))

    no = ([1, 2, 3], 0)
    assert trial(row(2), [row(4)]) == ([1, 4, 3], 1)
    assert trial(row(2), [row(4)], {2}) == no
    assert trial(row(2), [row(4)], old={1, 3}) == no  # first original, earlier overlay
    assert trial(row(2), [row(4)], alt={1, 2, 3, 4}) == no
    assert trial(row(2, direct=True), [row(4)]) == no
    assert trial(row(2, tier=2), [row(4)]) == no
    assert trial(row(2), [row(4, pool=5), row(5), row(6, canonical=False),
                          row(7, valid=False), row(8, tier=0)]) == no
    for feature in (dict(ready=True), dict(surge=True), dict(tier=3)):
        assert trial(row(2, **feature), [row(4, tier=3)]) == no
    assert trial(row(2), [row(4, direct=True), row(5, ready=True)]) == ([1, 5, 3], 2)

    # Characterize standalone input validation separately from ordinary captured events.
    seq = sample(((), (), ()))
    for invalid in (seq[:-1], [seq[0], dict(position=2, rows=None), *seq[2:]]):
        try:
            evaluate(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError('accepted a gap or truncated record')
    tail = evaluate([seq[0], *(dict(position=p, rows=None) for p in range(2, 13))])
    boolean = evaluate([dict(seq[0], chosen=[True, 2, 3], edges=False), *seq[1:]])
    assert (tail['positions'], tail['slots'], boolean['positions']) == (1, 3, 12)
    return dict(stats=dict(stats), forward=forward, reverse=reverse, earlier=earlier,
                malformed_gap_rejected=True, malformed_boolean_accepted=True)


if __name__ == '__main__':
    print(verify())
