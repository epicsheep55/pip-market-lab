"""All overlap tables consistent with the supplied anonymous margins."""
from itertools import product
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def check():
    summary = runpy.run_path(str(HERE/'limits.py'))['history']()
    c = summary['corrected']
    n = summary['timeout_rows']
    prior = (n-c['old_new_hint'], c['old_new_hint']-c['old_new_repeat'], c['old_new_repeat'])
    revised = (n-c['new_new_hint'], c['new_new_hint']-c['new_new_repeat'], c['new_new_repeat'])
    # Rows are prior outcomes. Columns are revised outcomes.
    # Order is no write, ordinary hint only, repeated hint.
    assert summary['repeat_intersection']['new_only'] == 0
    tables = []
    for a,b,d in product(range(revised[1]+1),repeat=3):
        x = ((prior[0]-a,a,0),(prior[1]-b,b,0),(prior[2]-revised[2]-d,d,revised[2]))
        if min(min(row) for row in x) < 0:
            continue
        if tuple(map(sum,zip(*x))) != revised:
            continue
        assert tuple(map(sum,x)) == prior
        assert sum(x[2][:2]) == summary['repeat_intersection']['old_only']
        assert sum(sum(row[:2]) for row in x[:2]) == summary['repeat_intersection']['neither']
        tables.append(x)
    assert len(tables) == 10
    old_only_hint = {x[1][0]+x[2][0] for x in tables}
    new_only_hint = {x[0][1] for x in tables}
    assert sorted(old_only_hint) == [274,275,276,277]
    assert sorted(new_only_hint) == [0,1,2,3]
    assert all(x[1][0]+x[2][0]-x[0][1]==274 for x in tables)
    return len(tables)


if __name__ == '__main__':
    print(check())
