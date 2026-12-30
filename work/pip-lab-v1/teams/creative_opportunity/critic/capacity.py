"""Clarify scheduled versus earliest-stop disjoint capacity in the first receipt."""
import json
import sys
from pathlib import Path
from challenge import HERE, PLAN, sha


def spans(days, held_to):
    # Earliest feasible decision minimizes final observed hour for constant held_to.
    picked = []
    last = -698
    for d in range(0, days * 24 - 97, 24):
        if d - 697 > last:
            picked.append(d)
            last = d + held_to
    assert all(r - l >= 120 and r - 697 > l + held_to for l, r in zip(picked, picked[1:]))
    return len(picked)


if __name__ == '__main__':
    assert sys.version_info[:2] == (3, 12)
    assert sha(HERE.parent / 'Plan.md') == PLAN
    prior = json.loads((HERE / 'Synthetic.json').read_text(encoding='utf-8'))
    assert sha(HERE / 'challenge.py') == prior['script_sha256']
    results = []
    for grp, cases in prior['capacity'].items():
        for old in cases:
            n = old['days']
            timed, early = spans(n, 97), spans(n, 1)
            assert old['maximum_disjoint_spans_on_daily_grid'] == timed <= early
            assert old['maximum_sales'] == (n // 5)
            results.append(dict(basket=grp, phase=old['name'], max_slots=n//5,
                                max_disjoint_scheduled_exit=timed, max_disjoint_earliest_stop=early))
    data = json.dumps(dict(clarifies='maximum_disjoint_spans_on_daily_grid in Synthetic is scheduled exits only',
                           synthetic_sha256=sha(HERE/'Synthetic.json'), code_sha256=sha(Path(__file__)),
                           bounds=results), sort_keys=True, indent=2)+'\n'
    path = HERE/'Capacity.json'
    if path.exists():
        assert path.read_bytes() == data.encode()
    else:
        path.write_bytes(data.encode())
    print(data)
