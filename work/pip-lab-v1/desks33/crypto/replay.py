"""Closed research replay. No arguments, provider, runtime, command, or order path."""
from __future__ import annotations

from collections import Counter, namedtuple
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy


HERE = Path(__file__).resolve().parent
FIELDS = ('liquidity_usd', 'btc_change_pct', 'sol_change_pct', 'volatility_pct', 'whale_wallets')
SizingView = namedtuple("SizingView", (*FIELDS, 'source'))
PURPOSE = {
    'WHALE_TRACKER': 'Check distinct large buyers and concentration.',
    'DEV_WATCHER': 'Check issuer history and adverse activity.',
    'RUG_GUARD': 'Veto unsafe authorities, holder concentration or weak locks.',
    'X_SENTIMENT': 'Check independent X activity and manipulation signals.',
    'VOLUME_ANALYST': 'Compare activity and independent flow with prior windows.',
    'LIQUIDITY_WARDEN': 'Check depth, locked liquidity and the same-pool quote.',
    'TG_SCANNER': 'Check independent Telegram activity and manipulation signals.',
    'MIGRATION': 'Check completed migration of this mint into this pool.',
    'POSITION_SIZER': 'Check capacity and size against the selected profile.',
    'SNIPER_EXEC': 'Check the chart trigger and route. No execution in this study.',
    'EXIT_MANAGER': 'Check a full exit and estimated round-trip loss.',
    'MACRO_CHIEF': 'Veto adverse macro conditions, incomplete exits or risk violations.'
}


def require(value):
    if not value:
        raise ValueError('Evidence differs from the closed study')


def signature(obj):
    return json.dumps(obj, ensure_ascii=True, separators=(',', ':'), sort_keys=True, allow_nan=False)


def shape(env, votes, faults):
    # Never merge incomplete, integer-as-bool, duplicate, or unknown labels.
    names = env['AGENTS']
    require(type(votes) is dict and set(votes) == set(names) and len(names) == 12)
    require(all(type(v) is bool for v in votes.values()))
    require(type(faults) is int and 0 <= faults <= 12)
    return tuple(votes[k] for k in names), faults


def summarize(env, key):
    """Display-only arithmetic. Does not issue, fabricate or change a ballot."""
    values, faults = key
    denied = tuple(name for name, yn in zip(env['AGENTS'], values, strict=True)
                   if name in env['VETOES'] and not yn)
    return sum(values), denied, faults


def compare_size(env, view, evidence):
    # The pre-vote calculation, independent review and prior cuts remain separate.
    e, ref = env["EIGHT"], env["REFERENCE"]
    require(e['reference_only'] is True and ref['reference_only'] is True)
    # The original engine's pure plan is reproducible from the five retained inputs.
    plan, _ = env["plan_and_limits"](view, e)
    count = env['count_calls']
    count.clear()
    # Read the exact three original expressions from v4 lines 958, 959 and 962.
    check, expanded, amount = (eval(snippet, env, {'token': view}) for snippet in env['snippets'])
    require(count == {'eight': 3, 'reference': 1} and check == plan)
    before = sum(count.values())
    require(expanded['target_8'] == amount == evidence['target_8'] == env['amount'](plan))
    require(expanded['target_10'] == evidence['target_10'])
    require(expanded['gas_micro'] == evidence['gas_micro'])
    require(signature(expanded['features']) == signature(evidence['features']))
    count.clear()
    # Research-only change. Scope is a single row AFTER the original evaluation.
    # Neither quote nor eligibility nor a previous decision may enter this function.
    eight_again = env['make_plan'](view, e)
    ten_again = env['make_plan'](view, ref)
    require(plan == eight_again and count == {'eight': 1, 'reference': 1})
    after = sum(count.values())
    proposed = dict(features=env["features"](view), target_8=env["amount"](eight_again),
                    target_10=env["amount"](ten_again),
                    gas_micro=int(Decimal(str(eight_again.gas_usd))*1_000_000))
    require(signature(expanded) == signature(proposed))
    return before, after, proposed


def versions(env, files):
    research, detail, obs, cuts = files
    require(research["transport"] is env["REFERENCE"] and research["profile"] is env["EIGHT"])
    require(detail["authorization"] is False)
    require(env['APPROVALS'] == 10 and env['VETOES'] == {'RUG_GUARD', 'MACRO_CHIEF'})
    require(set(PURPOSE) == set(env['AGENTS']))
    before = after = flags = fault_count = 0
    baseline_digest, shadow_digest = sha256(), sha256()
    memo, exact, passes, blocks = {}, set(), Counter(), Counter()
    guards = Counter()
    traces = []
    original_attempts, observed_delays = {}, []
    for index, (row, measurement) in enumerate(zip(detail["diagnostics"], detail["details"], strict=True)):
        batch, offset = divmod(index, 3)
        place = (batch+1, offset+1)
        sample = obs['cycles'][batch]['rows'][offset]
        cut = cuts[batch]['original'][offset]
        require(place == (row['position'], row['slot']) == (measurement['position'], measurement['slot']))
        require(cut['original'] == sample | {'attempt':None})
        require(all(signature(row[k]) == signature(v) for k, v in cut['inputs'].items()))
        require(sample['amount'] == row['target_8'] and tuple(sorted(row['features'])) == tuple(sorted(FIELDS)))
        # source is absent from the saved feature view. Passing None records that
        # omission. The pinned gas branch cannot run on either reference profile.
        view = SizingView(*(row['features'][x] for x in FIELDS), None)
        prev, new, projection = compare_size(env, view, row)
        before += prev
        after += new
        key = shape(env, row['votes'], row['faults'])
        truth = summarize(env, key)
        if key not in memo:
            memo[key] = summarize(env, key)
        require(memo[key] == truth)
        yes, vetoes, faults = truth
        require(type(row['yes']) is int and yes == row['yes'])
        require(yes < env['APPROVALS'] and 'MACRO_CHIEF' in vetoes and not faults)
        flags += len(key[0])
        fault_count += faults
        passes.update(name for name in env['AGENTS'] if row['votes'][name])
        blocks.update(vetoes)
        if row['reason'] == 'repeat':
            require(row['flags'] == {} and sample['attempt'] is None and sample['preflight'] is None)
            if sample['coin'] in exact:
                prior_pool, nominal, sent = original_attempts[sample['coin']]
                now = obs['cycles'][batch]
                ages = [now['screen_us']*1000-sent[0], now['screen_ns']-sent[1]]
                require(min(ages) > 12_000_000_000 and sample['pool'] == prior_pool)
                require(nominal == 600000 and sample['amount'] == 400000)
                observed_delays.append(ages)
        elif row['reason'] == 'assigned':
            require(sample['amount'] == 600000 and row['bps'] == 74 and sample['preflight'] is True)
            require(measurement['measures'] is None and measurement['fresh_all'] is False)
            exact.add(sample['coin'])
            original_attempts[sample['coin']] = (sample['pool'], sample['amount'],
                                                   measurement['handshakes']['entry'])
            reason = sample['attempt']['reason']
            first = measurement['amounts']['entry']
            require(first[0] == 600000 and first[2] == measurement['entry_minimum'])
            outcome = dict(position=place[0], slot=place[1], original_hold=reason,
                           entry_validated=measurement['entry_ok_us'] is not None,
                           reverse_requested='sale' in measurement['amounts'],
                           full_pair=False, realized_exit=None)
            if 'sale' in measurement['amounts']:
                reverse = measurement['amounts']['sale']
                require(first[2] == reverse[0] == 614086023 and reverse[2] == 569188)
                impact = abs(Decimal(measurement['impact']['sale']))
                require(impact > 1 and reason == 'exit_response')
                outcome.update(independent_excess_impact=True,
                               rejected_reverse_shortfall_at_par_before_fees_micro=570000-reverse[2])
            elif reason == 'entry_impact':
                require(abs(Decimal(measurement['impact']['entry'])) > 1)
            else:
                require(reason == 'entry_wrong_pool')
            traces.append(outcome)
        guards.update([row["reason"]])
        # Preserve exact original row identity, timing, first refusal and evidence.
        retained = {k: row[k] for k in projection}
        for dest, projected, counted in ((baseline_digest, retained, truth),
                                         (shadow_digest, projection, memo[key])):
            dest.update((signature([place, sample, row, measurement,
                                    projected, list(counted)]) + '\n').encode('ascii'))
    require(baseline_digest.digest() == shadow_digest.digest())
    require(len(exact)==3 and len(traces)==3 and flags==432 and len(observed_delays)==8)
    require(before==144 and after==72 and len(memo)==2 and not fault_count)
    require(passes == {'MIGRATION':4, 'RUG_GUARD':4})
    roles = [dict(id=k, name=env['ROLE_NAMES'][k], role=PURPOSE[k], veto=k in env["VETOES"],
                  state="historical_flags_only", yes=passes[k], not_yes=36-passes[k])
             for k in env["AGENTS"]]
    common = dict(rows=len(detail["diagnostics"]), vote_flags=flags, role_yes=dict(passes),
                  recorded_faults=fault_count, veto_not_yes=dict(blocks), holds=36,
                  approvals=0, known_pairs=0, assigned=3, decisions_changed=0,
                  original_reasons=dict(guards), public_request_count=sum(detail["counts"].values()),
                  order_price_requests=4, entry_requests=3, reverse_requests=1,
                  identity_checks=36, profile_checks=72, clock_checks_omitted=0)
    return dict(
        roles=roles, measured_assignments=traces,
        original=common | dict(final_diagnostic_plan_calls=before, display_summary_reductions=36,
                               evidence_binding_sha256=baseline_digest.hexdigest()),
        proposed=common | dict(final_diagnostic_plan_calls=after, display_summary_reductions=len(memo),
                               evidence_binding_sha256=shadow_digest.hexdigest()),
        saved=dict(final_diagnostic_plan_calls=before-after,
                   optional_display_reductions=36-len(memo), expensive_market_requests=0,
                   new_calls=0, measured_elapsed_seconds=None, fee_savings_usd=None),
        rule=dict(panel="flip12-v1", vote_count=12, threshold=env["APPROVALS"],
                  both_yes=sorted(env["VETOES"]), valid_complete_ballots_required=True,
                  invalid_duplicate_missing_or_fault="hold", reference_only=True,
                  history_variant_active=False, alternate_additional_required=env["optional_required"],
                  entry_approval_permitted=False, order_slippage_request_bps=74,
                  max_absolute_impact_percent="1", round_trip_minimum_percent="95",
                  final_cycle_seconds=30, pricing_seconds=20, pair_seconds=12),
        protection=dict(repeats_previously_suppressed=guards['repeat'],
                        repeats_after_assignment_never_reused=len(observed_delays),
                        minimum_elapsed_ns_by_clock=list(map(min, zip(*observed_delays))),
                        cross_slot_quote_reuse=0, stored_full_ballots=False,
                        expired_status_cleared=0, observed_position_count=0,
                        funded_fees_known=False, portfolio_return=None))


def replay():
    if not __debug__:
        raise RuntimeError("Assertions required for closed-study integrity")
    history = runpy.run_path(str(HERE/"stop_gap/history.py"))
    actual, files = history["checked"]()
    defs = runpy.run_path(str(HERE/'pinned.py'))
    registration = files[0]
    require(registration['trial'] == defs['TRIAL_PIN'] and registration['code'] == defs['CODE_PIN'])
    env = defs["setup"](registration["profile"], registration["transport"])
    both = versions(env, files)
    require(actual["preconditions"] == both["proposed"]["original_reasons"])
    return dict(study="native-sixty-closed-1", research_only=True, live_authority=False,
                nominal_micro_usdc=600000, capital_scenario_usd="8.00", cash_scenario_usd="7.40",
                historical=actual, **both, limitations=[
                    "Twelve stored boolean flags per slot. Reasons and confidence were not retained. No missing evidence was filled.",
                    "Only the final sizing expressions and projected arithmetic are recomputed. Market signals, timing and original decisions stay frozen.",
                    "A matching display summary cannot share a vote, prior quote, issuer clearance, amount or future eligibility across slots.",
                    "Four route requests produced zero verified pairs. Two have no exit response, and the other reverse failed.",
                    "No funded cost, confirmed exit, position, quote reuse, realized return or speed increase is established."
                ])


if __name__ == '__main__':
    print(json.dumps(replay(), sort_keys=True, allow_nan=False))
