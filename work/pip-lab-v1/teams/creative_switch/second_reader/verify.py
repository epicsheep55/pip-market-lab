"""Verify the immutable independent run and reconcile the primary output."""
from collections import Counter
import csv
from datetime import date, timedelta
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import HERE, DAY, archive, checked, digest, ensure_runtime, record, require
from rebuild import FEES, START, STYLES, TICKET, monday, opportunity

PROOF = '89e04bc411e6e535d744015d7a3c985f7900ab7549826ce72e5e4e4b1b9e8d83'
LEAD = '049b5196cb6baadbbca7821e51b80cc112c6f348ca09796e69a4c946e6d07f09'
MAIN = HERE.parent
LABELS = {'sold': 'closed', 'gap': 'unpriced', 'again': 'account_repeat'}
POLICIES = ('momentum', 'reversal', 'pressure', 'cautious',
            'prior', 'pooled', 'matched_momentum', 'matched_prior')


def recheck_sources():
    data = json.loads(checked(HERE / 'Reconstruction.json', PROOF))
    for entry, key in data['code'].items():
        checked(HERE / entry, key)
    checked(MAIN / 'Plan.md', data['rule'])
    checked(HERE.parents[2] / 'protocol.json', data['protocol'])
    for group, checks in data['sources'].items():
        for kind in ('json', 'bin'):
            checked(HERE.parents[2] / 'inputs' / (group + '.' + kind), checks[kind])
    return data


def failures(book, phase):
    summary = book['cautious']['summary']
    net = summary['net']
    comparisons = {'cash': 0, 'sol': book['sol']['net'] if book['sol'] else None}
    for other in ('momentum', 'prior', 'pooled', 'matched_prior', 'matched_momentum'):
        comparisons[other] = book[other]['summary']['net']
    invalid = [other for other in comparisons if comparisons[other] is None]
    against = [other for other, target in comparisons.items() if target is not None
               and net is not None and net <= target]
    if phase == 'later' and summary['sales'] < 100:
        against.append('sample')
    if net is None:
        invalid.append('cautious')
    else:
        for test in ('less_best', 'less_top_asset'):
            if summary[test] <= 0:
                against.append(test)
    return {'failed': against, 'unresolved': invalid, 'qualified': not (against or invalid)}


def overview(data):
    table = {}
    for group in ('majors', 'solana'):
        for phase in ('validation', 'later'):
            part = data[group][phase]
            admissions = {week: [details['pick'][p] for p in ('cautious', 'prior', 'pooled')]
                          for week, details in part['weeks'].items() if details['pick']['cautious']}
            for cost in ('standard', 'stress'):
                account = part[cost]
                cautious = account['cautious']['summary']
                metrics = dict(weeks=len(part['weeks']), admissions=admissions,
                               outcome=cautious, comparison=failures(account, phase))
                for ref in ('matched_momentum', 'matched_prior'):
                    other = account[ref]['summary']
                    delta = (cautious['net'] - other['net'] if other['net'] is not None
                             and cautious['net'] is not None else None)
                    metrics[ref] = dict(net=other['net'], sales=other['sales'], difference=delta)
                table['/'.join((group, phase, cost))] = metrics
    return table


def independent_daily(data):
    table = {}
    for group in ('majors', 'solana'):
        for phase in ('validation', 'later'):
            for cost in ('standard', 'stress'):
                for policy in POLICIES:
                    item = data[group][phase][cost][policy]
                    for row in item['rows']:
                        key = (group, phase, cost, policy, row['day'])
                        require(key not in table, 'duplicate independent record')
                        table[key] = row
    return table


def prices_used(source, day, event):
    if event['action'] not in ('sold', 'gap'):
        return {}
    prices = source[date.fromisoformat(day)][event['symbol']]
    result = {'entry': str(prices[1].opening)}
    if event['action'] == 'sold':
        result['exit'] = str(prices[22].opening)
    else:
        result['gap'] = f"{day}T{event['first_gap']:02d}:00Z"
    return result


def daily_check(data, sources, rows):
    lookup = independent_daily(data)
    activity = Counter()
    for candidate in rows:
        key = tuple(candidate[k] for k in ('group', 'phase', 'cost', 'policy', 'day'))
        group, phase, case, policy, day = key
        row = lookup.pop(key)
        action = row['action']
        label = LABELS.get(action, action)
        activity[label] += 1
        expected = dict(zip(('group', 'phase', 'cost', 'policy', 'day'), key, strict=True))
        expected.update(week=monday(date.fromisoformat(day)).isoformat(),
                        style=row['style'] or '', symbol=row['symbol'] or '', reason=label,
                        entry='', exit='', gap='')
        expected.update(prices_used(sources[group], day, row))
        if action in ('gap', 'halted'):
            expected.update(gross='', charge='', net='', settled='',
                            available=str(row['closed_cash'] - TICKET - FEES[case][1]))
        else:
            pnl = row.get('net', 0)
            gross = row.get('gross', 0)
            expected.update(gross=str(gross), charge=str(gross - pnl), net=str(pnl),
                            settled=str(row['closed_cash']), available=str(row['closed_cash']))
        require(candidate == expected, (key, candidate, expected))
    require(not lookup, 'missing primary records')
    return activity


def weekly_check(data, doc):
    weeks = Counter()
    require(set(doc) == {'majors/validation', 'majors/later', 'solana/validation', 'solana/later'})
    for key, block in doc.items():
        group, phase = key.split('/')
        expected = data[group][phase]['weeks']
        require(block.keys() == expected.keys())
        for w, item in expected.items():
            status = 'active' if item['pick']['cautious'] else 'insufficient'
            if None in item['old'].values() or None in item['last'].values():
                status = 'unpriced'
            require(block[w] == dict(choices=item['pick'], older=item['old'], latest=item['last'],
                                     status=status), (key, w, block[w], item))
            weeks[status] += 1
    return weeks


def shadow_check(data, sources, shadows):
    activity = Counter()
    tail = Counter()
    for group, market in sources.items():
        guesses = {}
        paper = {}
        for phase in ('validation', 'later'):
            child = data[group][phase]
            for table, name in ((guesses, 'guesses'), (paper, 'paper')):
                for key, item in child[name].items():
                    require(key not in table or table[key] == item, 'shared days diverged')
                    table[key] = item
        dates = sorted(guesses.keys())[1:]
        require(dates == sorted(shadows[group]))
        for day in dates:
            d = date.fromisoformat(day)
            observed = shadows[group][day]
            eligible = sum(None not in ([market[d-2*DAY][s][-1]] + market[d-DAY][s][:-1])
                           for s in market[d])
            require(eligible == observed['eligible'] and set(observed['styles']) == set(STYLES))
            for style in STYLES:
                if day in paper:
                    ticket = paper[day][style]
                else:
                    # These final dates never informed a later weekly choice.
                    tail[group] += 1
                    asset = guesses[day][style]
                    prior = guesses[(d - DAY).isoformat()][style]
                    ticket = dict(symbol=asset, **opportunity(market, d, asset, prior, 'standard'))
                action = ticket['action']
                label = LABELS.get(action, action)
                expected = dict(symbol=ticket['symbol'], standard=ticket.get('net', 0),
                                reason=label, **prices_used(market, day, ticket))
                require(expected == observed['styles'][style],
                        (group, day, style, expected, observed['styles'][style]))
                activity[label] += 1
    return activity, tail


def account_summary(part, case, policy):
    account = part[case][policy]
    item = account['summary']
    fee = FEES[case][1]
    unresolved = None
    for r in account['rows']:
        if r['action'] == 'gap':
            unresolved = dict(day=r['day'], symbol=r['symbol'],
                              gap=f"{r['day']}T{r['first_gap']:02d}:00Z",
                              available_after_entry=item['outside'], after_sell_reserve=item['outside']-fee)
    bought = item['sales'] + int(unresolved is not None)
    return dict(assets=item['counts'], available=item['outside'], booked=item['closed_net'],
                contributions=item['by_asset'], days=len(account['rows']),
                decisions={LABELS.get(tag, tag): count for tag, count in item['actions'].items()},
                deductions=item['costs'], distinct=len(item['counts']), draw=item['drawdown'],
                ending=item['terminal'], gross=item['gross'], net=item['net'],
                paid_to_enter=bought * (TICKET + fee), purchases=bought,
                sale_proceeds=item['sales'] * (TICKET + fee) + item['closed_net'],
                sales=item['sales'], unresolved=unresolved,
                weekly=Counter(w['pick'][policy] or 'cash' for w in part['weeks'].values()),
                winners=item['wins'], without_best_asset=None if unresolved else item['less_top_asset'],
                without_best_sale=None if unresolved else item['less_best'])


def summaries(data, results, sources):
    accounts = incomplete = controls = 0
    sol_dates = {}
    for key, window in results['windows'].items():
        group, phase = key.split('/')
        part = data[group][phase]
        require(part['begin'] == window['left'] and part['end_exclusive'] == window['right_exclusive'])
        for case in FEES:
            block = window[case]
            require(set(block['accounts']) == set(POLICIES))
            for policy in POLICIES:
                wanted = account_summary(part, case, policy)
                actual = block['accounts'][policy]
                require(actual == wanted, (key, case, policy, actual, wanted))
                accounts += 1
                incomplete += int(wanted['ending'] is None)
                sol_dates[group, phase, case, policy] = {
                    row['day'] for row in part[case][policy]['rows']
                    if row['action'] == 'sold' and row['symbol'].startswith('SOLUS')}
            ref = part[case]['sol']
            start = date.fromisoformat(part['begin'])
            end = date.fromisoformat(part['end_exclusive']) - DAY
            sol = next(symbol for symbol in sources[group][start] if symbol.startswith('SOLUS'))
            expected = dict(net=ref['net'], ending=START+ref['net'], charge=ref['gross']-ref['net'],
                            gross=ref['gross'], intermediate_missing=part[case]['sol_missing'],
                            entry=str(sources[group][start][sol][1].opening), entry_hour=str(start)+'T01:00Z',
                            exit=str(sources[group][end][sol][23].opening), exit_hour=str(end)+'T23:00Z')
            require(block['sol'] == expected and block['cash'] == START, (key, case, expected, block['sol']))
            controls += 2
            pnl = part[case]['cautious']['summary']['net']
            others = {p: part[case][p]['summary']['net'] for p in POLICIES if p != 'cautious'}
            others.update(cash=0, sol=ref['net'])
            deltas = {p: None if net is None or pnl is None else pnl-net for p, net in others.items()}
            require(deltas == block['comparison']['delta'], (key, case, deltas))
            require(failures(part[case], phase)['qualified'] == block['comparison']['passed'])
    overlaps = {}
    for k, dates in results['same_policy_SOL_dates_majors_solana'].items():
        case, policy, broad, alt = k.split('/')
        common = sol_dates['majors', broad, case, policy] & sol_dates['solana', alt, case, policy]
        require(sorted(common) == dates)
        if common:
            overlaps[k] = sorted(common)
    require(accounts == 64 == len(results['same_policy_SOL_dates_majors_solana']))
    return dict(account_summaries=accounts, unresolved=incomplete, passive_or_cash=controls,
                nonempty_shared_sol=overlaps)


def main():
    ensure_runtime()
    data = recheck_sources()
    result = json.loads(checked(MAIN / 'Results.json', LEAD))
    require(result['plan'] == data['rule'] and result['protocol'] == data['protocol'])
    checked(MAIN / 'switch.py', result['method'])
    documents = {key: checked(MAIN / key, key_hash) for key, key_hash in result['files'].items()}
    sources = {group: archive(group) for group in ('majors', 'solana')}
    daily = daily_check(data, sources, csv.DictReader(io.StringIO(documents['Decisions.csv'].decode())))
    require(sum(daily.values()) == result['rows'])
    weeks = weekly_check(data, json.loads(documents['Monday.json']))
    paper, tail = shadow_check(data, sources, json.loads(documents['Shadows.json']))
    summary = summaries(data, result, sources)
    conclusions = overview(data)
    qualified = all(part['comparison']['qualified'] for part in conclusions.values())
    require(qualified == result['eligible_for_research'])
    evidence = dict(independent=PROOF, primary=LEAD, method=digest(Path(__file__).read_bytes()),
                    daily=daily, weeks=weeks, shadow=paper, final_unneeded_shadow_recomputed=tail,
                    verdict=qualified, reconciliation=summary, accounts=conclusions)
    print('Daily', sum(daily.values()), daily)
    print('Weekly', sum(weeks.values()), weeks)
    print('Shadow', sum(paper.values()), paper, 'final observations', tail)
    print('Summaries', summary)
    print('Match', record('Match.json', evidence))


if __name__ == '__main__':
    main()
