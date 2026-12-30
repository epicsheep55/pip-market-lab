"""Isolate the scanner's issuer rotation and index ordering with synthetic signals."""
from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace as Box

ROOT = Path(__file__).resolve().parents[6] / "outputs/crypto_consensus"


def require(value, description):
    if not value:
        raise ValueError(description)


def isolated(source, name, **stubs):
    tree = ast.parse((ROOT / source).read_text(encoding="utf-8-sig"))
    definition, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(definition)), name)
    env = dict(__builtins__={f.__name__: f for f in (bool, type, frozenset, len, enumerate, max,
                                                       sorted, range, sum)}, ENTRY_READY="ready", **stubs)
    exec(compile(ast.Module(body=[definition], type_ignores=[]), source, "exec"), env)
    return env[name]


def candidate(index, *, strong=False, ready=True, hint=True):
    return Box(mint=index, pair=-index, migration_verified=True, source="live", dex_id="pumpswap",
               strong=strong, ready=ready, hint=hint, flow_at=100)


def check():
    def trigger(c):
        return "ready" if c.ready else "wait"

    rotate = isolated("data/feeds.py", "rotate_warned_lead", _entry_hint=lambda c, _: c.hint,
                      _flow_lead=lambda c, _: c.strong, _directional=lambda c, _: c.strong,
                      entry_signal=lambda c: (trigger(c),), _rank=lambda c: c.strong,
                      _cost_hint=lambda _: 0)
    order = isolated("core/opportunities.py", "quote_order", trigger=trigger,
                     rug_issues=lambda *_: False, recent_sale=lambda *_: True,
                     migration_problem=lambda *_: "", warning=lambda _: False,
                     dev_complete=lambda *_: False, volume_complete=lambda *_: True,
                     volume_signal=lambda c: c.strong, fresh=lambda *_: True,
                     MAX_AGE=120, accumulation_signal=lambda c: c.strong)
    a, b, c, d, e = (candidate(i, strong=(i == 1), ready=(i != 3)) for i in range(1, 6))
    chosen = [a, b, c]
    warned = frozenset({1})
    # Synthetic labels are integers. A is strongest, B ready but weaker, C unready.
    examples = [
        ("new lead", {}, [d], (), warned, [1, 2, 3]),
        ("same cycle", {1: 20}, [d], (), warned, [1, 2, 3]),
        ("one cycle ago", {1: 19}, [d], (), warned, [4, 2, 3]),
        ("nine cycles ago", {1: 11}, [d], (), warned, [4, 2, 3]),
        ("ten cycles ago", {1: 10}, [d], (), warned, [1, 2, 3]),
        ("exact retry", {1: 19}, [d], ((1, -1),), warned, [1, 2, 3]),
        ("other pool retry", {1: 19}, [d], ((1, -7),), warned, [4, 2, 3]),
        ("no alternative", {1: 19}, [], (), warned, [1, 2, 3]),
        ("unready alternative", {1: 19}, [candidate(4, hint=False)], (), warned, [1, 2, 3]),
        ("retry alternative", {1: 19}, [d], ((4, -4),), warned, [1, 2, 3]),
        ("warned alternative", {1: 19}, [d], (), frozenset({1, 4}), [1, 2, 3]),
        ("recent alternative", {1: 19, 4: 19}, [d], (), warned, [1, 2, 3]),
        ("two warnings one slot", {1: 18, 2: 19}, [d, e], (), frozenset({1, 2}), [1, 4, 3]),
    ]
    replaced = 0
    for label, seen, alternatives, retries, warnings, expected in examples:
        got = rotate(chosen, chosen + alternatives, warnings, seen, {}, retries, 20, 100)
        require([x.mint for x in got] == expected and [x.mint for x in chosen] == [1, 2, 3], label)
        changed = sum(old is not new for old, new in zip(chosen, got, strict=True))
        require(changed <= 1, label)
        replaced += changed
    orders = [
        ("market no warning", chosen, True, frozenset(), [0, 1, 2]),
        ("market with warning", chosen, True, warned, [1, 0, 2]),
        ("market no competing ready lead", [a, c], True, warned, [0, 1]),
        ("market both ready leads warned", chosen, True, frozenset({1, 2}), [0, 1, 2]),
        ("ordinary queue", chosen, False, warned, [0, 1, 2]),
    ]
    for label, items, market, warnings, expected in orders:
        indices = order(items, set(), 100, market=market, issuer_warnings=warnings)
        require(indices == expected and sorted(indices) == list(range(len(items))), label)
    return {"rotations": len(examples), "one_displacement": replaced, "orders": len(orders),
            "dropped_by_order": 0}


if __name__ == "__main__":
    print(check())
