"""Anonymous post-selection discovery and lookup accounting for one synthetic scan."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
TEAM = HERE.parents[1]


def require(ok, why):
    if not ok:
        raise ValueError('PIP-466 synthetic count bridge: ' + why)


def bridge(funnel, *, observed_sets, excluded, waiting, request_sets, receipts, missing_sources):
    """Consume only recorded inputs and final request outcomes. Emit aggregate counts."""
    require(type(missing_sources) is int and missing_sources >= 0, 'source coverage')
    population = frozenset().union(*observed_sets)
    excluded = population.intersection(excluded)
    requested = frozenset().union(*request_sets)
    require(sum(map(len, request_sets)) == len(requested), 'duplicate request path')
    require(requested.isdisjoint(excluded), 'reserved lookup')
    require(waiting.isdisjoint(requested | excluded), 'overlapping reasons')
    require(population == excluded | waiting | requested, 'incomplete source partition')
    require(requested == receipts.keys(), 'missing or unexpected receipt class')

    rows = {stage: dict.fromkeys(funnel['FIELDS'][stage], 0) for stage in ('discovery', 'lookup')}
    rows['discovery'].update(held_or_reserved=len(excluded), waiting_or_overflow=len(waiting),
                             lookup=len(requested))
    for priced, identity_status, forwarded in receipts.values():
        require(type(priced) is bool and type(forwarded) is bool and
                (identity_status is None or type(identity_status) is bool), 'outcome type')
        # A received amount does not independently confirm a market identity.
        if not priced:
            require(not forwarded and identity_status is None, 'contradictory missing price')
            label = 'missing_price'
        elif identity_status is not True:
            label = 'identity_unverified'
        elif forwarded:
            label = 'priced'
        else:
            label = 'unattributed'
        rows['lookup'][label] += 1
    return funnel['audit'](len(population), rows, complete=missing_sources == 0)


def build():
    require(sys.version_info[:2] == (3, 12), 'Python 3.12')
    helpers = runpy.run_path(str(HERE.parent / 'round6/check.py'))
    ops, clock, hashes = helpers['load']()
    require(hashes == json.loads((HERE.parent / 'round6/Counts.json').read_text())['source_ast_sha256'],
            'source fragments')
    module = TEAM / 'funnel.py'
    funnel = runpy.run_path(str(module))
    snapshot, now = helpers['snapshot'], helpers['NOW']
    clock.at = now
    # One anonymous logical opportunity has three memberships. Another is held.
    items = [f'private_fixture_{i}' for i in range(8)]
    shared, held, unknown, absent, context_only, changed, watched, waiting = items
    ordinary = (shared, held, unknown, absent)
    ctx = SimpleNamespace(baseline=(shared, context_only), leads=(shared, context_only))
    excluded = frozenset((held,))
    active = tuple(item for item in ordinary if item not in excluded)
    context = ops['_context_ids'](ctx, excluded.union(active), {}, now)
    require(context == [context_only], 'context overlap')
    old = {m: ops['_WatchedPool'](('original', 'pumpswap', 'synthetic'), now-300, now-60,
                                  now-10 if m == waiting else now-60)
           for m in (shared, changed, watched, waiting)}
    state = SimpleNamespace(_watched=old.copy(), reviewed={}, _watch_poll=None, client=[],
                            funded_search=True, search_sol_price=None)
    chosen = set(active).union(context)
    rechecks = ops['_watch_due'](state, chosen, excluded, now)
    require(set(rechecks) == {changed, watched}, 'watch overlap')
    regular = {m: snapshot(m, now) for m in chosen if m != absent}
    extra = {m: snapshot(m, now, pair='changed' if m == changed else 'original') for m in rechecks}
    observed = regular | extra
    revisited = ops['_watch_quotes'](state, regular, extra, excluded, now)
    require(set(revisited) == {watched} and changed not in state._watched, 'changed watch')
    forwarded = set(regular).union(revisited)
    # Independent synthetic identity observations. One ordinary price has no
    # matching identity evidence, even though the source forwarded its row.
    expected = {m: w.identity for m, w in old.items()}
    expected[context_only] = ('original', 'pumpswap', 'synthetic')
    outcomes = {}
    for m in chosen.union(rechecks):
        row = observed.get(m)
        identity = None
        if row is not None and m in expected:
            identity = (row.pair, row.dex_id, row.quote_mint) == expected[m]
        outcomes[m] = (row is not None, identity, m in forwarded)
    require(outcomes[unknown] == (True, None, True) and outcomes[changed] == (True, False, False),
            'unconfirmed and changed')
    require(outcomes[shared] == (True, True, True), 'shared opportunity')

    inputs = dict(observed_sets=(ordinary, ctx.leads, tuple(old)), excluded=excluded,
                  waiting=frozenset((waiting,)), request_sets=(active, tuple(context), tuple(rechecks)),
                  receipts=outcomes, missing_sources=1)
    before = deepcopy(inputs)
    result = bridge(funnel, **inputs)
    require(before == inputs, 'passivity')
    require(result['considered'] == 8 and result['inputs_complete'] is False, 'visible union')
    require(result['stages']['discovery'] == dict(held_or_reserved=1, waiting_or_overflow=1,
                                                  lookup=6, unattributed=0), 'discovery')
    require(result['stages']['lookup'] == dict(missing_price=1, identity_unverified=2,
            confirmed_ineligible_pool=0, warming_only=0, priced=3, unattributed=0), 'lookup')
    require(result['demand'] == result['observation'] == 'unknown' and
            all(result[k] is None for k in ('reader_handoffs', 'candidates_with_entry_attempt',
                                            'two_way_summaries')), 'unknown later activity')
    invalid = [
        dict(request_sets=inputs['request_sets'] + ((shared,),)),
        dict(request_sets=inputs['request_sets'] + ((held,),)),
        dict(waiting=frozenset((waiting, shared))),
        dict(receipts={m: v for m, v in outcomes.items() if m != unknown}),
    ]
    rejected = 0
    for patch in invalid:
        try:
            bridge(funnel, **(inputs | patch))
        except ValueError as exc:
            require('private_fixture_' not in str(exc), 'disclosure through error')
            rejected += 1
    require(rejected == len(invalid), 'invalid inputs accepted')
    incorrect = deepcopy(result['stages'])
    incorrect['pool'] = dict.fromkeys(funnel['FIELDS']['pool'], 0)
    incorrect['pool']['ranked'] = len(forwarded)
    try:
        funnel['audit'](result['considered'], incorrect, complete=False)
    except ValueError:
        pass
    else:
        raise ValueError('PIP-466 accepted an unverified row at the next stage')
    branches = ('ordinary', 'context', 'watch')
    def branch_counts(groups):
        return {name: len(g) for name, g in zip(branches, groups, strict=True)}
    overlap = sum(sum(m in group for group in inputs['observed_sets']) > 1 for m in items)
    require(overlap == 1 and len(forwarded) == 4, 'shared and forwarded')
    report = dict(synthetic=True, observed_memberships=branch_counts(inputs['observed_sets']),
                  overlap_items=overlap, omitted_optional_sources=inputs['missing_sources'], entire_population=None,
                  discovery_lookups=branch_counts(inputs['request_sets']),
                  verified_forwarded=result['stages']['lookup']['priced'], synthetic_rows_forwarded=len(forwarded),
                  rejected_invalid_batches=rejected, wrong_downstream_population_rejected=True,
                  observed_prefix=result,
                  funnel_sha256=hashlib.sha256(module.read_bytes()).hexdigest())
    require(not any(item in json.dumps(report) for item in items), 'disclosure in counts')
    return report


def serialized():
    return json.dumps(build(), indent=2, allow_nan=False) + '\n'


if __name__ == '__main__':
    require(serialized() == (HERE / 'Counts.json').read_text(encoding='utf-8'), 'Counts.json')
    print('PIP-466 verified the anonymous mixed-source bridge and four refusal controls.')
