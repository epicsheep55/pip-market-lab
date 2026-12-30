"""Independent PIP-171 reconstruction. Does not read the lead's answers."""
import csv
from datetime import datetime, UTC
from fractions import Fraction
import io
import json
from pathlib import Path
import sys

from archive import HERE, TEAM, CHECKED, START, FEES, Slot, need, read, sha, check_order

LOW, HIGH, CENT = 420_000, 620_000, 10_000
EARLY, LATE = 8_080_000, 8_800_000
ARMS = {'none': (None, False), 'early': (EARLY, False), 'delayed': (LATE, False),
        'brake': (None, True), 'early_brake': (EARLY, True)}
KEYS = ('source','cost','variant','arm')


def date_string(source, stamp):
    moment = datetime.fromtimestamp(stamp, UTC)
    return moment.strftime('%Y-%m-%d' if source == 'btc' else '%Y-%m-%dT%H:%MZ')


def affordable(growth, fixed, target, exact):
    # Search the short list of whole-cent tickets. Both fees must fit.
    for stake in ([target] if exact else range(target, LOW-1, -CENT)):
        all_in = stake + 2 * fixed
        if 10 * all_in <= growth and all_in <= 820_000:
            return stake
    return 0


def lock(high, trigger):
    if trigger is None or high <= trigger:
        return 0
    return (high-trigger) >> 1


def reduce_size(total, high):
    return high > EARLY and 2 * total <= EARLY + high


def drawdown(values):
    # A settlement may only be compared with a preceding or current high.
    return max(max(values[:i+1]) - amount for i, amount in enumerate(values))


def best_slot(slots):
    winner = max((s.net for s in slots), default=0)
    return next((k for k,s in enumerate(slots,1) if winner > 0 and s.net == winner), None)


def simulate(source, cost, variant, arm, slots, hold):
    check_order(slots)
    key = dict(source=source, cost=cost, variant=variant, arm=arm)
    skip = best_slot(slots) if variant == 'drop_best' else None
    threshold, brake = ARMS[arm]
    fixed = FEES[cost][1]
    history = [START]
    incoming = outgoing = vault = denials = 0
    stopped = False
    ledger, lock_dates = [], []
    for i, opportunity in enumerate(slots, 1):
        # No next price, holding time, sale reason, rank or symbol enters sizing.
        previous = history[-1]
        available = previous - vault
        high = max(history)
        aimed = LOW if brake and reduce_size(previous, high) else HIGH
        stake = 0
        if i != skip:
            if not stopped:
                stake = affordable(available, fixed, aimed, source == 'btc')
            if not stake:
                denials += 1
                stopped |= affordable(available, fixed, LOW, True) == 0
        transfer = 0
        paid = received = net = None
        if stake:
            paid = stake + fixed
            outgoing += paid
            need(available - paid >= fixed, 'unfunded exit charge')
            received = opportunity.receipt(stake, cost)
            incoming += received
            net = received - paid
            # Treat a lock as reassigning cash, never a charge or extra return.
            cash = START + incoming - outgoing
            need(previous + net == cash, 'money conservation')
            history.append(cash)
            candidate = lock(max(history), threshold)
            transfer = candidate - vault
            need(0 <= transfer <= max(0, net), 'lock from loss or old principal')
            need(available - paid + received - transfer == cash - candidate >= 0, 'growth conservation')
            if transfer:
                lock_dates.append((date_string(source, opportunity.exit), len(history)-1))
            vault = candidate
        ledger.append(dict(**key, slot=i, symbol=opportunity.symbol, entry=date_string(source, opportunity.entry),
                           exit=date_string(source, opportunity.exit), stake=stake, paid=paid, received=received,
                           net=net, total=history[-1], growth=history[-1]-vault, core=vault,
                           peak=max(history), transfer=transfer, braked=int(stake > 0 and aimed == LOW)))
    at = lock_dates[0][1] if lock_dates else None
    tail = history[at:] if at is not None else []
    account = dict(**key, sales=len(history)-1, total=history[-1], growth=history[-1]-vault,
                   core=vault, peak=max(history), draw=drawdown(history), minimum=min(history),
                   net=incoming-outgoing, paid=outgoing, received=incoming, locks=len(lock_dates),
                   braked=sum(r['braked'] for r in ledger), denied=denials,
                   first_lock=lock_dates[0][0] if lock_dates else None,
                   after_net=tail[-1]-tail[0] if tail else None,
                   after_draw=drawdown(tail) if tail else None,
                   after_min=min(tail) if tail else None,
                   hold_total=START+hold['net'] if hold['net'] is not None else None,
                   hold_gaps=hold['missing_hours'])
    return account, ledger


def edge_checks():
    passed = []
    def test(statement, note):
        need(statement, note)
        passed.append(note)
    for cost, (_, fixed) in FEES.items():
        for target in (LOW,HIGH):
            boundary = 10 * (target+2*fixed)
            for exact in (False,True):
                expected = 0 if exact or target == LOW else HIGH-CENT
                prefix = f'{cost} {target} exact={exact}'
                test(affordable(boundary, fixed, target, exact) == target, prefix + ' funded at equality')
                test(affordable(boundary-1, fixed, target, exact) == expected, prefix + ' one micro below')
    for bound in (EARLY,LATE):
        test([lock(bound+x, bound) for x in (-1,0,1,2,3,4)] == [0,0,0,1,1,2],
             f'cumulative rounding at {bound}')
    test(not reduce_size(EARLY, EARLY), 'brake requires new high above buffer')
    test(reduce_size(EARLY, EARLY+1), 'one micro above buffer, falls back')
    test(not reduce_size(EARLY+1, EARLY+1), 'one micro above buffer, stays high')
    test(reduce_size(EARLY+2, EARLY+5) and not reduce_size(EARLY+3, EARLY+5),
         'brake uses floor at odd midpoint')
    test(drawdown([8,4,13,10]) == 4, 'no future peak in drawdown')
    test(drawdown([8,9,7,15,10]) == 5, 'later drawdown uses later peak')
    dummy = dict(net=None, missing_hours=28)
    def artificial(ratios):
        return [Slot('TEST', 86400*(2*i+1), 86400*(2*i+2), Fraction(r), 'test', HIGH, 1)
                for i, r in enumerate(ratios)]
    lots = artificial([2,0,1,1])
    test(best_slot(lots) == 1, 'earliest tied winner')
    _, rows = simulate('btc','standard','full','early_brake',lots,dummy)
    test([r['stake'] for r in rows] == [HIGH, HIGH, LOW, LOW], 'brake responds only after realized loss')
    test(rows[0]['core'] > 0 and len({r['core'] for r in rows}) == 1,
         'restoring earlier gains never releases protected cash')
    suffix = artificial([2,0,20,1])
    _, altered = simulate('btc','standard','full','early_brake', suffix, dummy)
    test(rows[:2] == altered[:2] and rows[2]['stake'] == altered[2]['stake'],
         'future price cannot change earlier balances or its own stake')
    try:
        check_order([lots[0], lots[0]])
    except ValueError:
        passed.append('duplicate slot denied')
    else:
        raise ValueError('duplicate slot accepted')
    failed, records = simulate('majors','stress','full','early',artificial([2]+[0]*18),dummy)
    test(failed['denied'] > 1 and failed['growth'] < 10*(LOW + 12_400), 'halt below minimum')
    test(failed['core'] == records[0]['core'] > 0 and records[-1]['stake'] == 0,
         'no restart from old reserve even after repeated affordability failures')
    test(failed['hold_total'] is None and failed['hold_gaps'] == 28, 'missing passive remains unknown')
    test(all(r['net'] is None for r in records if not r['stake']), 'no false settlement on refused ticket')
    return passed


def csv_bytes(rows):
    buf = io.StringIO(newline='')
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


def save_once(path, data):
    if path.exists():
        need(path.read_bytes() == data, 'independent evidence changed ' + path.name)
    else:
        with path.open('xb') as target:
            target.write(data)


def proof():
    need(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, 'Python 3.12 -B required')
    freeze = (TEAM / 'Freeze.json').read_bytes()
    spec = json.loads(freeze)['sealed']
    need(spec['plan'] == sha((TEAM/'Plan.md').read_bytes()), 'changed plan')
    cases, holds = read()
    need(all(spec['inputs'][p] == h for p,h in CHECKED.items()), 'different source in lead freeze')
    tests = edge_checks()
    answers, log, baseline = [], [], []
    for (source,cost), slots in sorted(cases.items()):
        hold = holds[source,cost]
        baseline.append(dict(source=source, cost=cost, slots=len(slots), omitted=best_slot(slots),
                             hold=hold, standard_label='original cost assumptions' if cost == 'standard' else 'higher charges'))
        for variant in ('full','drop_best'):
            for arm in ARMS:
                account, events = simulate(source, cost, variant, arm, slots, hold)
                if arm == 'none' and variant == 'full':
                    need([e['net'] for e in events] == [s.net for s in slots], 'original settled result differs')
                answers.append(account)
                log.extend(events)
    need(len(answers) == 80 and len(log) == 6960, 'study shape')
    return answers, log, dict(freeze_sha256=sha(freeze), sources=CHECKED, inputs=baseline,
                              boundary_checks=tests, accounts=len(answers), slots=len(log),
                              simulated_sales=sum(a['sales'] for a in answers),
                              denials=sum(a['denied'] for a in answers), confirmed_trades=0)


if __name__ == '__main__':
    accounts, log, facts = proof()
    data = csv_bytes(accounts)
    save_once(HERE/'Independent.csv', data)
    facts['independent_csv'] = sha(data)
    facts['ledger_hash'] = sha(csv_bytes(log))
    facts['code'] = {f:sha((HERE/f).read_bytes()) for f in ('Scope.md','archive.py','reconstruct.py')}
    save_once(HERE/'Audit.json', (json.dumps(facts, indent=2, sort_keys=True)+'\n').encode())
    print(len(accounts), 'accounts,', len(log), 'slots,', len(facts['boundary_checks']), 'edge checks')
