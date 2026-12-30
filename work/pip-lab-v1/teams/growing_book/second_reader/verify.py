"""Compare the independently sealed PIP-195 replay with the lead's output."""
from collections import Counter
import csv
import io
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source import (HERE, HOUR, LAB, LEDGERS, PERIODS, PROTOCOL, GROUPS, ROLES, check,
                    digest, pinned, read_original, recover, runtime, seal, start, ym)

ORIGINAL = '9df64cbf9f48ba9bf3360502f0b8e34e6f7ea5a3b526c0e55ac37c2891229eab'
ARCHIVE = '690b3c02b6f29062dd7b21a43bf9bf4eb3b7ec60dc5c88ab891c22322e32d51d'
LEAD = '39b82412f7a772bcc2426010a7119276cd0bee3e1d571bfc2490bbe755f8ef55'
ROOT = HERE.parent
KEY = ('group', 'phase', 'policy', 'sizing', 'cost')


def immutable():
    x = json.loads(pinned(HERE / 'Reconstruction.json', ORIGINAL))
    for path, key in x['files'].items():
        pinned(HERE / path, key)
    pinned(ROOT / 'Plan.md', x['plan'])
    pinned(ROOT / 'Coverage.md', x['coverage'])
    return x


def compare_sources(data):
    expected = json.loads(pinned(ROOT / 'Calendars.json', ARCHIVE))
    rules, markets, rows, counts = recover()
    _, books = read_original()
    checks = dict(standard_calendars=len(rows), all_native_accounts=counts['books'],
                  all_native_closed=counts['sales'], standard_starts=counts['standard_opportunities'],
                  standard_closed=counts['standard_sales'], standard_no_entry=counts['standard_no_entry'],
                  standard_unknown=counts['standard_unresolved'],
                  feature_rows=sum((LAB/'inputs'/(g+'.jsonl')).read_bytes().count(b'\n') for g in GROUPS))
    source_records, held = {}, {}
    for (group, phase, role), candidates in rows.items():
        i = PERIODS.index(phase)
        left, right = rules['periods'][group][i:i+2]
        a, b = start(left), start(right)
        signals = books[group, phase, 'standard', role]['audit']
        audit = dict(signals, no_signal=signals['reviews'] - signals.get('signals', 0),
                     unreviewed=(b-a)//(6*HOUR)-signals['reviews'])
        events = [dict(decision=r['decision'], entry=r['entry'], kind=r['event'], native=r['original_size'],
                       net=r['original_net'], observed=r['final'], ratio=r['ratio'], symbol=r['symbol'])
                  for r in candidates.values()]
        source_records[f'{group}/{phase}/{role:02d}'] = dict(audit=audit, events=events, duration=rules['hours'][role-1],
                                                              earliest=a, right=b, role=role)
        sol = next(k for k in markets[group] if k.startswith('SOLUS'))
        first, last = markets[group][sol][a+HOUR][0], markets[group][sol][b-HOUR][0]
        held[f'{group}/{phase}'] = dict(left=left, right=right, symbol=sol, first=first, last=last, ratio=last/first)
    results = dict(calendars=source_records, checks=checks, controls=held, labels=rules['arms'],
                   plan=data['plan'], protocol=PROTOCOL, receipt=LEDGERS, sources=rules['sources'])
    check(results == expected, ('source disagreement', [k for k in results if results[k]!=expected[k]]))
    return checks, rows


def account_iter(data):
    for group in GROUPS:
        for phase in PERIODS[1:]:
            book = data[group][phase]
            for cost in ('standard','stress','lower'):
                for method, amounts in book[cost]['scenarios'].items():
                    for sizing, account in amounts.items():
                        yield (group, phase, method, sizing, cost), account


def validate_csv(blob, generated):
    rows = csv.DictReader(io.StringIO(blob.decode('utf-8-sig')))
    count = 0
    for actual in rows:
        key = tuple(actual[k] for k in KEY) if 'policy' in actual else (actual['group'], actual['phase'])
        identifier = generated[0](key, actual)
        record = generated[1].pop(identifier)
        expected = {k: '' if v is None else str(v) for k, v in record.items()}
        check(actual == expected, (identifier, {k:(expected.get(k),actual.get(k))
                                              for k in expected.keys() | actual.keys() if actual.get(k)!=expected.get(k)}))
        count += 1
    check(not generated[1], ('missing rows', list(generated[1])[:4]))
    return count


def role_rows(data):
    selected = {}
    monthly = {}
    for group in GROUPS:
        for phase in PERIODS[1:]:
            label = group+'/'+phase
            selected[label] = {}
            for m, details in data[group][phase]['choices'].items():
                selected[label][m] = details['monthly'] or 0
                for role, summary in details['scores'].items():
                    positive = summary['net'] > 0
                    state = ('missing' if summary['excluded'] else 'idle' if not summary['count']
                             else 'positive' if positive else 'nonpositive')
                    monthly[(group,phase,m,int(role))] = dict(group=group, phase=phase,
                        month=m, source_phase=details['source'], prior_month=details['prior'],
                        role=role, chosen=int(details['monthly']==int(role)), status=state,
                        score=None if summary['excluded'] else summary['net'], known_net=summary['net'],
                        closed=summary['count'], pending=len(summary['pending']), boundary=len(summary['boundary']),
                        earlier_opens=summary['from_earlier'], no_entry=len(summary['canceled']),
                        gap=summary['gaps'][0] if summary['gaps'] else None,
                        latest_known=summary['latest']+HOUR if summary['latest'] else None)
    return selected, monthly


def assemble(identity, account, book):
    key = dict(zip(KEY,identity,strict=True))
    summary = account['summary']
    fee = {'standard':3100, 'lower':310, 'stress':6200}[key['cost']]
    candidates = {r['decision']:r for r in account['opportunities']}
    purchases = [r for r in candidates.values() if r['action'] in ('gap','closed')]
    lots = []
    pre_peak = 8000000
    worst = 0
    for r in purchases:
        sold = r['action'] == 'closed'
        lots.append(dict(**key, role=r['role'], decision=r['decision'], symbol=r['symbol'], entry=r['entry'],
                         observed=r['final'], kind=r['event'], stake=r['ticket'], settled_before=r['equity_before'],
                         fee=fee, debit=r['ticket']+fee, available_open=r['after_buy'], ratio=r['ratio'],
                         gross=r.get('gross'), fees=r.get('fees'), credit=r.get('credit'),
                         receipt=r['credit']-fee if sold else None, net=r.get('net'), settled_after=r.get('ending')))
        if sold:
            pre_peak = max(pre_peak,r['ending'])
            worst = max(worst,100*(pre_peak-r['ending'])/pre_peak)
    months = summary['exposure_months']
    source_gap = summary['source_only']
    actual_gap = summary['unpriced']
    problem = None
    if actual_gap:
        problem = dict(kind='open_position', time=actual_gap['final'], role=actual_gap['role'],
                       symbol=actual_gap['symbol'],entry=actual_gap['entry'],stake=actual_gap['ticket'])
    elif source_gap:
        missing = summary['censored'][ym(source_gap)]
        problem = dict(kind='source_censored',time=source_gap,role=missing['role'],original_gap=missing['gap'])
    bars = []
    holdings, credits = {}, Counter()
    for r in purchases:
        observed = r['final'] if r['action']=='closed' else book['exclusive']
        for t in range(r['decision']+HOUR*6, observed+1, HOUR*6):
            check(t not in holdings)
            holdings[t] = r
        if r['action'] == 'closed':
            credits[(r['final']//(HOUR*6)+1)*HOUR*6] += r['net']
    known = 8000000
    for d in range(book['first'], book['exclusive'], HOUR*6):
        known += credits[d]
        m = ym(d)
        role = months[m]['role'] or 0
        row = candidates.get(d)
        holding = holdings.get(d)
        blocked = (m in summary['censored'] and summary['censored'][m]['gap'] + HOUR <= d)
        failed = problem and problem['time'] < d
        if failed:
            reason = 'halted'
        elif d == source_gap:
            reason = 'censored'
        elif row is not None:
            reason = {'closed':'bought', 'gap':'bought', 'overlap':'overlap', 'canceled':'no_entry',
                      'unaffordable':'limit', 'under_minimum':'minimum'}[row['action']]
            check(known == row['equity_before'])
        elif role == 0:
            reason = 'cash'
        else:
            reason = 'occupied' if holding else 'no_start'
        bars.append(dict(**key, month=m,decision=d,role=role,scheduled=int(bool(row)),
                         symbol=row['symbol'] if row else None, held_role=holding['role'] if holding else None,
                         source_unavailable=int(blocked), prior_settled=None if failed else known,
                         free_before=None if failed else holding['after_buy'] if holding else known,
                         request=row.get('requested') if row else None,action=reason))
    basis = 8000000
    ledger = []
    for m,x in months.items():
        delta=x['booked']
        status = 'unknown' if x['net'] is None else 'loss' if delta<0 else 'gain' if delta>0 else 'flat'
        buys = [lot for lot in lots if ym(lot['entry'])==m]
        sales = [lot for lot in lots if lot['net'] is not None and ym(lot['observed'])==m]
        open_lots = [lot for lot in lots if ym(lot['entry']) <= m and
                     (lot['net'] is None or ym(lot['observed']) > m)]
        check(len(open_lots)<=1 and len(buys)==x['buys'] and len(sales)==x['sales'])
        prior = None if problem and problem['time'] < start(m) else basis
        basis += delta
        free = basis - sum(lot['debit'] for lot in open_lots)
        ledger.append(dict(**key, month=m,role=x['role'] or 0,status=status,opening_settled=prior,
                           purchases=len(buys),sales=len(sales),known_net=delta,net=x['net'],
                           ending_settled=basis if x['net'] is not None else None,
                           available=free if x['net'] is not None else None,debits=sum(r['debit'] for r in buys),
                           receipts=sum(r['receipt'] for r in sales),open_at_end=len(open_lots),
                           carried_role=open_lots[0]['role'] if open_lots else None,
                           from_prior_month=sum(ym(r['entry'])<m for r in sales),exposed_hours=x['exposed_hours'],
                           blocked=sum(t['month']==m and t['action'] in ('minimum','limit') for t in bars)))
    tally = Counter(t['action'] for t in bars)
    shared = ('final','net','booked','available','missing','gross','fees','purchases','sales','wins','stake_min',
              'stake_max','per_asset','peak','without_best','without_asset','without_month','winning_months',
              'losing_months','flat_months','unknown_months','exposed_hours','switches','direct_switches',
              'to_cash','from_cash')
    result = dict(key, **{k:summary[k] for k in shared})
    # The reader records credits before the flat exit charge. The lead reports receipts after it.
    result.update(complete=problem is None,unresolved=problem,source_censored=int(bool(source_gap)),
                  outside_after_reserve=summary['free'],paid=sum(r['debit'] for r in lots),
                  closed_credits=summary['closed_credits']-fee*summary['sales'],
                  stop_sales=sum(r['kind']=='stop' for r in lots),
                  stakes_above_62=sum(r['stake']>620000 for r in lots),
                  stakes_below_62=sum(r['stake']<620000 for r in lots),stake_total=sum(r['stake'] for r in lots),
                  count_by_asset=Counter(r['symbol'] for r in lots if r['net'] is not None),
                  distinct=len(summary['per_asset']),reviews=len(bars),actions=tally,scheduled=summary['schedule'],
                  rejected=tally['minimum']+tally['limit'],drawdown=summary['draw'],drawdown_pct=round(worst,9),
                  span_hours=(book['exclusive']-book['first'])//HOUR,cross_month_sales=sum(r['from_prior_month'] for r in ledger),
                  months=ledger, cash_months=sum(not r['role'] for r in ledger))
    return result, lots, bars, ledger


def lead_files(data):
    verified = json.loads(pinned(ROOT/'Computed.json', LEAD))
    receipt = json.loads(pinned(ROOT/'Freeze.json',verified['freeze']))
    check(receipt['calendars']==ARCHIVE and receipt['plan']==data['plan'] and receipt['coverage']==data['coverage'])
    pinned(ROOT/'portfolio.py',receipt['method'])
    sources = json.loads(pinned(ROOT/'SourceLock.json',receipt['source_lock']))
    pinned(ROOT/'archive.py',sources['method'])
    return {n:pinned(ROOT/n,h) for n,h in verified['files'].items()}


def verify_ledgers(data, files):
    choices, scores = role_rows(data)
    check(choices==json.loads(files['Choices.json']))
    counts = dict(choices=sum(len(c) for c in choices.values()))
    counts['scores'] = validate_csv(files['Scores.csv'],(lambda k,o:k+(o['month'],int(o['role'])),scores))
    accounts = {}
    pos, rev, month = {}, {}, {}
    for k,acct in account_iter(data):
        result, lots, reports, closing = assemble(k,acct,data[k[0]][k[1]])
        accounts[k]=result
        for table, items, column in ((pos,lots,'decision'),(rev,reports,'decision'),(month,closing,'month')):
            for row in items:
                check((k,row[column]) not in table)
                table[k,row[column]]=row
    found = json.loads(files['Accounts.json'])
    for actual in found:
        key=tuple(actual[k] for k in KEY)
        want=accounts.pop(key)
        check(want == actual, (key,{k:(want.get(k),actual.get(k)) for k in actual.keys()|want.keys()
                                    if actual.get(k)!=want.get(k)}))
    check(not accounts)
    counts['accounts']=len(found)
    counts['positions']=validate_csv(files['Positions.csv'],(lambda k,r:(k,int(r['decision'])),pos))
    counts['reviews']=validate_csv(files['Reviews.csv'],(lambda k,r:(k,int(r['decision'])),rev))
    counts['months']=validate_csv(files['Months.csv'],(lambda k,r:(k,r['month']),month))
    return counts


def pairs(a,b):
    if a['summary']['net'] is None or b['summary']['net'] is None:
        return None
    ledger = {}
    for side,study in enumerate([a,b]):
        for e in study['opportunities']:
            if e['action']!='closed':
                continue
            k=(e['decision'], e['symbol'], e['entry'], e['final'], e['event'])
            match=ledger.setdefault(k,[None,None])
            check(match[side] is None)
            match[side]=(e['ticket'], e['net'])
    result=dict(left_only=0,right_only=0,shared=0,shared_larger=0,shared_smaller=0,
                shared_net=0, left_net=0, avoided_right_net=0)
    for g,f in ledger.values():
        if g and f:
            result['shared']+=1
            result['shared_larger']+=int(g[0]>f[0])
            result['shared_smaller']+=int(g[0]<f[0])
            result['shared_net']+=g[1]-f[1]
        elif g:
            result['left_only']+=1
            result['left_net']+=g[1]
        else:
            result['right_only']+=1
            result['avoided_right_net']-=f[1]
    result['net']=sum(result[x] for x in ('shared_net','left_net','avoided_right_net'))
    check(result['net']==a['summary']['net']-b['summary']['net'])
    return result


def overlaps(data):
    held, starts = {},{}
    for k,account in account_iter(data):
        held[k],starts[k]=set(),set()
        for sale in account['opportunities']:
            if sale['action'] not in ('gap','closed') or not sale['symbol'].startswith('SOLUS'):
                continue
            starts[k].add(sale['decision'])
            hours=sale['hour_bins']-int(sale['action']=='gap')
            held[k].update(sale['entry']+i*HOUR for i in range(hours))
    common={}
    for k in starts:
        if k[0]!='majors':
            continue
        for phase in PERIODS[1:]:
            right=('solana',phase,*k[2:])
            name='/'.join((*k[2:],k[1],phase))
            common[name]=dict(common_priced_hours=len(held[k] & held[right]),
                              same_starts=sorted(starts[k] & starts[right]))
    return common


def verify_effects(data, files, counts):
    labels = json.loads(pinned(ROOT/'Calendars.json',ARCHIVE))
    reference=labels['controls'] # All raw control prices already checked against the reader's own tapes.
    differences, passives, tests = {},{},{}
    for group in GROUPS:
        for phase in PERIODS[1:]:
            block=data[group][phase]
            ctl=reference[group+'/'+phase]
            for profile in ('standard','stress','lower'):
                k='/'.join([group,phase,profile])
                details=block[profile]
                books=details['scenarios']
                arithmetic=details['attribution']
                passive=details['sol']
                passives[k]=dict(cash=details['cash'], sol_net=passive['net'],
                                 sol_final=details['cash']+passive['net'],sol_gross=passive['gross'],
                                 sol_costs=passive['fees'], entry=block['first']+HOUR, exit=block['exclusive']-HOUR,
                                 entry_price=ctl['first'],exit_price=ctl['last'],stake=620000,symbol=ctl['symbol'])
                by_size={p:pairs(v['Growth'],v['Flat']) for p,v in books.items()}
                for p, count in by_size.items():
                    prior=arithmetic['sizing'][p]
                    if count is None:
                        check(prior is None)
                    else:
                        check(prior['total']==count['net'] and prior['size_effect']==count['shared_net'])
                role = {q:pairs(books['Monthly'][q],books['Matched11'][q]) for q in ('Growth','Flat')}
                timing = {q:pairs(books['Matched11'][q],books['Role11'][q]) for q in ('Growth','Flat')}
                both = pairs(books['Monthly']['Growth'],books['Role11']['Flat'])
                differences[k]=dict(sizing=by_size, role_change=role, active_months=timing,
                                    monthly_growth_less_always_flat=both, bridge=arithmetic['against_flat11'])
                diffs={key.lower():v for key,v in arithmetic['differences'].items()}
                failures=[reason.lower() for reason in arithmetic['failed']]
                # Show the threshold result on lower costs too, while excluding it from eligibility.
                if phase=='later' and profile=='lower' and books['Monthly']['Growth']['summary']['sales']<100:
                    failures.append('sales')
                unknowns=[reason.lower() for reason in arithmetic['unavailable']]
                tests[k]=dict(differences=diffs,failed=failures,unknown=unknowns,
                              sensitivity_only=not arithmetic['decision_case'],passed=not(failures or unknowns))
    controls=json.loads(files['Controls.json'])
    check(passives==controls,'control mismatch')
    expected=json.loads(files['Attribution.json'])
    check(differences==expected,[k for k in expected if expected[k] != differences[k]])
    joint=overlaps(data)
    check(joint==json.loads(files['Overlap.json']),'overlap mismatch')
    audit = [account['summary'] for k,account in account_iter(data)]
    receipt=dict(accounts=len(audit), scored_role_months=counts['scores'], account_months=counts['months'],
                 reviews=counts['reviews'], positions=sum(s['purchases'] for s in audit),
                 closed=sum(s['sales'] for s in audit), missing_purchases=sum(s['missing'] for s in audit),
                 missing_schedules=sum(s['source_only'] is not None for s in audit),
                 roles=labels['labels'], tested=tests, passed=data['qualified'])
    check(receipt==json.loads(files['Tests.json']), 'test result mismatch')
    return dict(controls=len(controls), overlap=len(joint), attributions=len(differences),
                complete_terms=sum(item['bridge'] is not None for item in differences.values()),
                unresolved_terms=sum(item['bridge'] is None for item in differences.values()), tests=receipt)


def main():
    runtime()
    data=immutable()
    sources, _ = compare_sources(data)
    lead=lead_files(data)
    counts=verify_ledgers(data,lead)
    effects=verify_effects(data,lead,counts)
    payload=dict(independent=ORIGINAL, lead=LEAD, calendar=ARCHIVE,
                 check=digest(Path(__file__).read_bytes()),sources=sources,matched=counts,effects=effects)
    print('Original evidence',sources)
    print('Matching records',counts)
    print('Attribution', {k:v for k,v in effects.items() if k!='tests'})
    print('Study qualification',effects['tests']['passed'])
    print('Match',seal('Match.json',payload))


if __name__ == '__main__':
    main()
