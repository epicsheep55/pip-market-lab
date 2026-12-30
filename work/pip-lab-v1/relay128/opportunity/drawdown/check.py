"""Replay archived settlements only. No new prices or decisions. Default is read-only."""
import csv
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal as D, Inexact, localcontext
from itertools import product
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
RESULT = HERE / 'Result.json'
START, MAX_DEBIT, RATE = D(8), D('.62'), D('.001')
HOUR = timedelta(hours=1)
END = datetime.fromisoformat('2026-12-01T00:00Z')
ROUNDS = {24: 47, 48: 61, 72: 59}
KEYS = set(product(('full', 'restart'), ('kucoin', 'binance'), ('0', '200')))


def require(test, message):
    if not test:
        raise ValueError(message)


def key(row):
    return row['window'], row['feed'], row['micro']


def index(rows, by=key):
    look = {by(row): row for row in rows}
    require(len(look) == len(rows), 'Duplicate account key')
    return look


def episode(cash, labels):
    # PIP-433 maximum settled dollar decline. As in PIP-431, advance on
    # matching peaks and retain the first trough if two dollar drops tie.
    high = peak = trough = 0
    drop = D(0)
    for i, balance in enumerate(cash):
        if balance >= cash[high]:
            high = i
        elif cash[high] - balance > drop:
            peak, trough = high, i
            drop = cash[peak] - balance
    recovery = next((labels[i] for i in range(trough + 1, len(cash))
                     if cash[i] >= cash[peak]), None) if drop else labels[0]
    return dict(cash=cash[-1], minimum=min(cash), below_start=sum(x < START for x in cash),
                drop=drop, peak=labels[peak], trough=labels[trough],
                peak_cash=cash[peak], trough_cash=cash[trough], recovered_at=recovery)


def marks(reference, events, booked, refunded):
    """Bound the unchanged PIP-431 hourly path without reading a price archive."""
    require(D(reference['settled_drop']) == booked['drop'], 'PIP-431 mismatch')
    require(reference['marked_peak_kind'] == reference['marked_trough_kind'] == 'mark',
            'Only mark-to-mark episodes supported')
    a, b = (datetime.fromisoformat(reference[f'marked_{p}_at']) for p in ('peak', 'trough'))
    # The earlier close is recorded before any same-time sale. Even allowing
    # the entire stop hour, no possible stop time straddles a boundary here.
    for t, is_stop, _ in events:
        if is_stop:
            require(all(not (t <= z <= t + HOUR) for z in (a, b)), 'Stop overlaps a mark')
    credits = sum((amount for t, _, amount in events if a <= t < b), D(0))
    previous = D(reference['marked_drop'])
    require(previous == D(reference['marked_peak_equity']) - D(reference['marked_trough_equity']),
            'Archived marked drop differs from endpoints')
    lower = max(refunded['drop'], previous - credits)
    require(lower <= previous, 'Inconsistent hourly bound')
    return dict(peak=reference['marked_peak_at'], trough=reference['marked_trough_at'],
                interval_credits=credits, lower=lower, upper=previous,
                exceeds_settled=lower > refunded['drop'])


def replay(hours, account, duration, rows, hourly):
    window, feed, micro = key(account)
    fixed = D(micro) / 1_000_000
    start = datetime.fromisoformat(('2025' if window == 'full' else '2026') + '-08-01T00:00Z')
    require(not account['problem'] and all(D(account[k]) == 0 for k in
            ('missing', 'unresolved', 'outstanding_debit')), 'Unpriced or open account')
    labels, events = ['start'], []
    original, adjusted, gross = [START], [START], [START]
    debits, fees = D(0), D(0)
    stops = stop_over = 0
    available = []
    for row in rows:
        decision, entry, exit_at = (datetime.fromisoformat(row[x]) for x in ('decision','entry','exit'))
        require(start <= decision and (decision - start) % (6 * HOUR) == timedelta(0)
                and entry == decision + HOUR and entry + hours * HOUR < END, 'Entry clock')
        require(not events or events[-1][0] < decision, 'Reused an occupied review')
        stop = row['reason'] == 'stop'
        require((stop and entry <= exit_at < entry + hours * HOUR) or
                (row['reason'] == 'time' and exit_at == entry + hours * HOUR), 'Exit clock')
        q, buy, sell, debit, credit, net = (D(row[k]) for k in
                ('units','buy','sell','debit','credit','net'))
        require(q > 0 and q * buy >= D('.42') and sell > 0, 'Invalid price or quantity')
        require(q * buy * (1 + RATE) + fixed == debit
                and q * sell * (1 - RATE) - fixed == credit
                and credit - debit == net, 'Fee, debit or credit mismatch')
        require(min(MAX_DEBIT, original[-1]/10) == D(row['cap']) ==
                min(MAX_DEBIT, adjusted[-1]/10) >= debit, 'Debit cap mismatch')
        # No fee credit is available for this purchase until the sale completes.
        available.append(adjusted[-1] - debit)
        fee = q * (buy + sell) * RATE + 2 * fixed
        require(0 < fee and net + fee == q * (sell - buy) <= D(row['gross']), 'Credit mismatch')
        labels.append(row['exit'])
        events.append((exit_at, stop, fee))
        debits += debit
        fees += fee
        original.append(original[-1] + net)
        adjusted.append(available[-1] + credit + fee)
        gross.append(gross[-1] + D(row['gross']))
        require(original[-1] == D(row['settled']) == adjusted[-1] - fees, 'Settlement mismatch')
        if stop:
            stops += 1
            require(sell <= buy * D('.85'), 'Stop exit above threshold')
            stop_over += int(-(net + fee) > debit * D('.15'))
    require(len(rows) == int(account['sales']) == int(duration['sales'])
            and stops == int(account['stops']) == int(duration['stops'])
            and debits == D(duration['debit']) and D(duration['fixed']) == 2 * len(rows) * fixed
            and original[-1] == D(account['cash']) == D(duration['cash']) == D(account['remaining_cash'])
            and gross[-1] - START == D(duration['gross']) == D(account['gross'])
            and gross[-1] - original[-1] == D(account['cost']) == D(duration['cost']),
            'Account coverage differs')
    booked, refunded, ceiling = (episode(x, labels) for x in (original, adjusted, gross))
    require(D(account['drawdown']) == booked['drop'] >= refunded['drop'] >= ceiling['drop'],
            'Archived drawdown or credit ordering differs')
    result = dict(window=window, feed=feed, micro=int(micro), hours=hours, sales=len(rows),
                  stops=stops, stops_losing_over_15pct_of_debit_after_credit=stop_over,
                  credits=fees, min_uncommitted_after_debit=min(available),
                  booked=booked, refunded=refunded, gross_only_drop=ceiling['drop'],
                  drop_reduction=booked['drop'] - refunded['drop'])
    if hourly:
        result['hourly_bounds'] = marks(hourly, events, booked, refunded)
    return result


def build():
    hashes = {}

    def read(path):
        data = (LAB / path).read_bytes()
        hashes[path] = hashlib.sha256(data).hexdigest()
        return list(csv.DictReader(data.decode('utf-8-sig').splitlines()))

    durations = index(read('progress50/ideas/round61/Durations.csv'),
                      lambda row: (int(row['hours']), key(row)))
    hourly = index(read('progress50/costs/round61/Summary.csv'))
    require(set(hourly) == KEYS and len(durations) == 24, 'Missing comparisons')
    cases = []
    for hours, run in ROUNDS.items():
        root = f'progress50/ideas/round{run}/'
        accounts = index(read(root + 'Accounts.csv'))
        sales = defaultdict(list)
        for row in read(root + 'Sales.csv'):
            sales[key(row)].append(row)
        require(set(sales) == set(accounts) == KEYS, 'Case coverage')
        for k, account in accounts.items():
            cases.append(replay(hours, account, durations[hours, k], sales[k],
                                hourly[k] if hours == 72 else None))
    summary = dict(accounts=len(cases), settled_rows=sum(x['sales'] for x in cases),
                   stops=sum(x['stops'] for x in cases),
                   stops_losing_over_15pct_of_debit_after_credit=sum(
                       x['stops_losing_over_15pct_of_debit_after_credit'] for x in cases),
                   smaller_drops=sum(x['drop_reduction'] > 0 for x in cases),
                   episodes_changed=sum(any(x['booked'][k] != x['refunded'][k]
                                            for k in ('peak', 'trough')) for x in cases),
                   hourly_lower_above_refunded_settled=sum(x['hourly_bounds']['exceeds_settled']
                                                           for x in cases if 'hourly_bounds' in x),
                   positive_gross_only_drops=sum(x['gross_only_drop'] > 0 for x in cases))
    for stage in ('booked','refunded'):
        summary[stage] = dict(positive_drops=sum(x[stage]['drop'] > 0 for x in cases),
            largest_drop=max(x[stage]['drop'] for x in cases),
            dipped_below_start=sum(x[stage]['minimum'] < START for x in cases),
            ended_below_start=sum(x[stage]['cash'] < START for x in cases),
            lowest_settlement=min(x[stage]['minimum'] for x in cases),
            worst_peak_unrecovered=sum(x[stage]['recovered_at'] is None for x in cases))
    return dict(summary=summary, accounts=cases, inputs_sha256=hashes,
        method=[
            'PIP-433 has no drawdown gate. Its plan requires the end balance comparisons and, on full histories, sale count and robustness exclusions.',
            'The archived summary in progress50/ideas/round61/retest/primary.py tracks maximum dollar decline from $8 or a later settled high. Purchase debits and open marks are excluded from this statistic.',
            'Each modeled purchase debits the original full amount. At its sale only, add both commissions and fixed charges to proceeds. Quantities, adverse prices, ticks, stops, and exit hours stay fixed. Gross-only removes the separate price effects too.',
            'Amounts are dollars. Times are recorded UTC exit hours. Stops may occur anywhere in the hour. Null recovery means the worst settled peak remained unrecovered before December 1, 2026 UTC.',
            'For 72 hours only, hold original PIP-431 marks fixed. Each path value gains cumulative completed-sale refunds. Drops cannot increase. The old worst hourly episode loses only credits between its marks. This and the new settled drop give lower bounds. No hour was repriced.',
            'The histories overlap. The 15% figure is an adjusted purchase price trigger, not a cap on realized loss as a share of the original debit. No trade or forward evidence.'
        ])


def main():
    with localcontext() as context:
        context.prec = 60
        context.traps[Inexact] = True
        result = build()
    out = json.dumps(result, default=lambda value: format(value, 'f'), indent=2) + '\n'
    if sys.argv[1:] == ['--emit']:
        RESULT.write_text(out, encoding='utf-8', newline='\n')
    else:
        require(not sys.argv[1:], 'Usage: check.py [--emit]')
        require(RESULT.read_text(encoding='utf-8') == out, 'Changed result or input')
    print(json.dumps(result['summary'], default=str))


if __name__ == '__main__':
    main()
