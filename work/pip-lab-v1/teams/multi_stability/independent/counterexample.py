"""Illustrative eligibility cliff. Uses no market observations."""
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from challenge import ABOVE, FLAT, SYM, ROOT, bind, digest, exact, jump, oracle


def examine():
    rule = bind()
    examples = {}
    for label, calm in [('exact_flat', FLAT), ('slight_rise', ABOVE)]:
        h = dict(zip(SYM, [calm, jump(6000), jump(6000)], strict=True))
        assert list(map(exact, h.values())) == [1200, 6000, 6000]
        w = rule.weights(h)
        assert w == oracle(h)
        # $40,000 account with each basis point worth four dollars.
        cash = 4 * (10_000 - sum(w.values()))
        up_requirement = Fraction(4000, 40000 - cash)
        down = 4 * w['GLD'] // 5
        assert down * 5 == 4 * w['GLD']
        examples[label] = dict(weights=w, cash=cash,
            hypothetical_20pct_loss_in_first_name_only=down,
            uniform_gain_needed_on_invested_portion_for_4000=str(up_requirement))
    assert examples['exact_flat']['cash'] == 28572
    assert examples['slight_rise']['cash'] == 8572
    assert examples['exact_flat']['hypothetical_20pct_loss_in_first_name_only'] == 0
    assert examples['slight_rise']['hypothetical_20pct_loss_in_first_name_only'] == 4000
    return dict(synthetic_only=True, before_costs=True,
                sha256=digest(ROOT / 'counterexample.py'), cases=examples)


if __name__ == '__main__':
    result = examine()
    f = ROOT / 'Cliff.json'
    b = (json.dumps(result, indent=2, sort_keys=True) + '\n').encode()
    if not f.exists():
        with f.open('xb') as out:
            out.write(b)
    assert f.read_bytes() == b
    print(digest(f), result)
