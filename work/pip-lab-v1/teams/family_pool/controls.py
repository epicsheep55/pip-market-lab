"""Preset economic checks and a retrospective overlap audit. No selection logic uses historical schedules."""
import json
from pool import START, CANCELED, PAID, MISSING, require
from study import LAB, SCHEDULE, read, UNIVERSES, PERIODS


def full(record):
    return not record['unresolved'] and len(record['positions']) == record['sold']


def compare(records, repriced, diagnostic):
    checks = {}
    for group in UNIVERSES:
        for policy in ['family', 'raw']:
            window_checks = {}
            for period in PERIODS:
                prefix = group+'|'+period+'|'
                key = prefix+'standard|'+policy
                r, raw = records[key], records[prefix+'standard|raw']
                fixed, high = repriced[prefix+policy], records[prefix+'higher|'+policy]
                clean = full(r)
                hold_clean = r['sol'] is not None and diagnostic[key]['sol_gaps'] == 0
                tests = dict(all_priced=clean, cash=clean and r['net'] > 0,
                             sol_complete=hold_clean, beats_sol=clean and hold_clean and r['net'] > r['sol'],
                             remove_best=clean and r['without_best'] is not None and r['without_best'] > 0)
                if policy == 'family':
                    tests.update(raw_complete=full(raw), beats_raw=clean and full(raw) and r['net'] > raw['net'])
                if period == 'later':
                    tests.update(hundred=r['sold'] >= 100, higher_priced=full(high),
                                 higher_cash=full(high) and high['net'] > 0,
                                 fixed_funded=fixed['net'] is not None,
                                 fixed_cash=fixed['net'] is not None and fixed['net'] > 0)
                window_checks[period] = dict(passed=all(tests.values()), tests=tests,
                                             failed=[k for k, passed in tests.items() if not passed])
            checks[group+'|'+policy] = dict(passed=all(v['passed'] for v in window_checks.values()),
                                            windows=window_checks)
    return dict(overall=all(checks[g+'|family']['passed'] for g in UNIVERSES), paths=checks)


def ledger(record, proceeds):
    """Attach per-sale gross movement and cost, and preserve missing outcomes as null."""
    return [[d, coin, principal, proceeds[d][0], proceeds[d][0]-net, net]
            if outcome in PAID else [d, coin, principal, None, None, None]
            for d, coin, principal, outcome, h, net in record['positions']]


def calendar(signals):
    original = json.loads(read(LAB/'teams/week_reference/Screen.json', SCHEDULE))
    require(len(original) == 48)
    calendars = {}
    for segment, stream in signals.items():
        group, period = segment.split('|')
        choices = {r[0]: r[4] for r in stream}
        per_arm = []
        for arm in range(1, 13):
            source = original[f'{group}|{arm}|{period}']
            events = source['events']
            require(len(events) == source['scheduled'] == len(set(row[0] for row in events)))
            for d, name, size, code, ignored in events:
                require(choices[d][arm-1] == name, 'prior selection differs')
                require(code in ('closed', 'canceled', 'unresolved'))
            per_arm.append({(row[0], row[1]) for row in events})
        calendars[segment] = per_arm
    return calendars


def filled(record, lots):
    ans = {(d, n): leg for (d, n, _, why, _, _), leg in zip(record['positions'], lots, strict=True)
           if why not in CANCELED}
    require(len(ans) == record['bought'])
    return ans


def amounts(data, pairs, meaningful):
    out = dict(starts=len(pairs), sold=sum(data[k][5] is not None for k in pairs))
    for i, tag in enumerate(['principal', 'gross', 'cost', 'net'], 2):
        out[tag] = sum(data[k][i] for k in pairs) if meaningful else None
    return out


def opportunity(signals, accounts, lots, diagnostics):
    prior = calendar(signals)
    overlap = {}
    for segment, stream in signals.items():
        all_choices = {row[0]: row[4] for row in stream}
        by_rule = prior[segment]
        union = set.union(*by_rule)
        prior_clock = {p[0] for p in union}
        for rate in ('standard', 'higher'):
            path = segment+'|'+rate
            result = dict(original_starts=sum(map(len, by_rule)), prior_union=len(union),
                          prior_clock=len(prior_clock))
            f, r = path+'|family', path+'|raw'
            clean = full(accounts[f]) and full(accounts[r])
            for selfkey, otherkey in [(f, r), (r, f)]:
                self_trades = filled(accounts[selfkey], lots[selfkey])
                other_trades = filled(accounts[otherkey], lots[otherkey])
                self_keys, other_keys = set(self_trades), set(other_trades)
                require(all(n in all_choices[d] for d, n in self_keys), 'not nominated')
                novel = self_keys - union
                new_times = sum(d not in prior_clock for d, n in novel)
                extra = self_keys - other_keys
                opposite_clock = {p[0] for p in other_keys}
                result[selfkey.split('|')[-1]] = dict(
                    starts=len(self_keys), against_each=[len(self_keys-c) for c in by_rule],
                    absent_from_union=len(novel), fresh_time=new_times,
                    old_time_new_symbol=len(novel)-new_times, never_nominated=0,
                    unique_to_policy=amounts(self_trades, extra, clean),
                    common=amounts(self_trades, self_keys & other_keys, clean),
                    other_coin_same_time=sum(d in opposite_clock for d, n in extra),
                    new_relative_to_both=len(novel-other_keys),
                    new_relative_to_union=amounts(self_trades, novel, full(accounts[selfkey])))
            result['difference'] = None
            if clean:
                delta = {k: diagnostics[f][k]-diagnostics[r][k]
                         for k in ['closed_gross', 'closed_cost', 'closed_fixed', 'closed_net',
                                   'turnover_in', 'risk_principal_hours']}
                delta['slots_hours'] = sum(n*(u-v) for n, (u, v) in enumerate(
                    zip(diagnostics[f]['risk_hours'], diagnostics[r]['risk_hours'], strict=True)))
                delta['sales'] = accounts[f]['sold']-accounts[r]['sold']
                result['difference'] = delta
                require(delta['closed_net'] == delta['closed_gross']-delta['closed_cost'])
                require(delta['closed_net'] == sum(result['family'][k]['net']-result['raw'][k]['net']
                                                    for k in ('common', 'unique_to_policy')))
            overlap[path] = result
    return overlap
