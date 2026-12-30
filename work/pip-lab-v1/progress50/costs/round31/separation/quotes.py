"""Two archived practice minima, in micro-USDC at assumed dollar parity.

The 20,000 per leg was a reference setting. The two immediate quotes have
different raw lots, unresolved costs and no funded or timed sale evidence.
Their order and units come from round29/Scope.md and round29/Review.md.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path


PIN = 'ce065fd65d2318dc2aab366943649e99929a10638ba5b7ee29925e42d4c4a325'
LOTS = (('first', 395_910, 491_351, False), ('filtered', 395_337, 490_993, True))


def _require(ok):
    if not ok:
        raise ValueError('Unverified practice quote or conflicting evidence status')


def _fields(data, **expected):
    _require(type(data) is dict)
    for key, wanted in expected.items():
        _require(key in data and type(data[key]) is type(wanted) and data[key] == wanted)


def _extract(saved):
    _fields(saved, unit='micro-USDC at par', verified_trades=0, live_authority=False)
    archive = saved.get('archive')
    _fields(archive, observations=30, guarded=11, category_matches=30,
            guarded_category_matches=11, usable=0, guarded_usable=0,
            target_supported=False, matched_minimum=None)
    settings = archive.get('reference_settings')
    _require(type(settings) is list and len(settings) == 3)
    for row, (size, count) in zip(settings, ((500_000, 12), (750_000, 17), (820_000, 1)), strict=True):
        _fields(row, principal=size, observations=count, reference_fee=20_000)
    quotes = archive.get('rehearsals')
    _require(type(quotes) is list and len(quotes) == len(LOTS))
    result = {}
    for row, (name, units, minimum, labels) in zip(quotes, LOTS, strict=True):
        _fields(row, principal=500_000, minimum_units=units, sale_units=units,
                sale_minimum=minimum, labels_supported=labels, same_quantity=True,
                same_assets=True, quote_only=True, counterfactual_only=True,
                actual_cost_status='unresolved')
        result[name] = row['sale_minimum']
    return result


def _read(raw):
    _require(sha256(raw).hexdigest() == PIN)
    return _extract(json.loads(raw))


def pairs():
    """Return the two practice minima only. Neither price transfers to a funded case."""
    path = Path(__file__).resolve().parents[2] / 'round29' / 'Results.json'
    _require(path == path.resolve() and path.is_file())
    return _read(path.read_bytes())


def check():
    """Synthetic mutation checks. No disk access or market observations."""
    settings = [dict(principal=p, observations=n, reference_fee=20_000)
                for p, n in ((500_000, 12), (750_000, 17), (820_000, 1))]
    quotes = [dict(principal=500_000, minimum_units=u, sale_units=u, sale_minimum=m,
                   labels_supported=ok, same_quantity=True, same_assets=True, quote_only=True,
                   counterfactual_only=True, actual_cost_status='unresolved')
              for u, m, ok in ((395_910, 491_351, False), (395_337, 490_993, True))]
    data = dict(unit='micro-USDC at par', live_authority=False, verified_trades=0,
                archive=dict(observations=30, guarded=11, category_matches=30,
                             guarded_category_matches=11, usable=0, guarded_usable=0,
                             target_supported=False, matched_minimum=None,
                             reference_settings=settings, rehearsals=quotes))
    _require(_extract(data) == {'first': 491_351, 'filtered': 490_993})
    # Each mutation uses a new copy. Matching token count alone never proves funding.
    tests = [
        ('unsealed source', lambda d: _read(json.dumps(d).encode('utf-8'))),
        ('different currency', lambda d: d.update(unit='lamports')),
        ('claimed authority', lambda d: d.update(live_authority=True)),
        ('claimed trade', lambda d: d.update(verified_trades=1)),
        ('category matches used as prices', lambda d: d['archive'].update(usable=30)),
        ('historical quote promoted', lambda d: d['archive'].update(matched_minimum=490_993)),
        ('target relabeled as supported', lambda d: d['archive'].update(target_supported=True)),
        ('entire sample treated as exact size', lambda d: d['archive']['reference_settings'][0].update(observations=30)),
        ('reference changed to zero', lambda d: d['archive']['reference_settings'][0].update(reference_fee=0)),
        ('same principal reordered', lambda d: d['archive']['rehearsals'].reverse()),
        ('practice reused twice', lambda d: d['archive'].update(rehearsals=[quotes[1], quotes[1]])),
        ('one record missing', lambda d: d['archive']['rehearsals'].pop()),
    ]
    for label, edit in tests:
        altered = deepcopy(data)
        try:
            edit(altered)
            _extract(altered)
        except ValueError:
            continue
        raise AssertionError(label)
    changes = [
        ('other principal', 0, dict(principal=750_000)),
        ('other sale lot', 0, dict(sale_units=395_337)),
        ('other minimum', 1, dict(sale_minimum=491_351)),
        ('swapped both units', 1, dict(minimum_units=395_910, sale_units=395_910)),
        ('one unit short', 1, dict(sale_units=395_336)),
        ('floating principal', 0, dict(principal=500_000.0)),
        ('floating proceeds', 1, dict(sale_minimum=490_993.0)),
        ('different asset', 1, dict(same_assets=False)),
        ('quantity flag absent', 0, dict(same_quantity=None)),
        ('unsupported route relabeled', 0, dict(labels_supported=True)),
        ('same lot claimed as funded', 1, dict(quote_only=False)),
        ('counterfactual promoted', 1, dict(counterfactual_only=False)),
        ('claimed known costs', 1, dict(actual_cost_status='known')),
    ]
    for label, position, fields in changes:
        altered = deepcopy(data)
        altered['archive']['rehearsals'][position].update(fields)
        try:
            _extract(altered)
        except ValueError:
            continue
        raise AssertionError(label)
    return 1 + len(tests) + len(changes)
