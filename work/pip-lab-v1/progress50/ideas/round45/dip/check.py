"""PIP-383. Calendar arithmetic only. No prices, service calls, or simulations of cash."""
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
import json
import sys

assert sys.version_info[:2] == (3, 12) and sys.flags.no_site and sys.flags.isolated
assert __debug__ and sys.dont_write_bytecode
LAB = Path(__file__).resolve().parents[4]
PINS = {
    'progress50/source/Plan.md': 'c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420',
    'progress50/continuation/Plan.md': 'b8eb685653aa86ac6fb14bdd700f8ba411c6be65bffb30272cc24be207a69afa',
    'progress50/support/Plan.md': 'cc452a1fffa7270308b562a9b336d85dea473c16c88f7ce6c246833beeff7059',
    'teams/quantity_hold/Plan.md': '64d5e5042c73fe323eb961c568b81098ea50d4a29a6af5ae90ba9085b7e8eb6a',
}
PRIOR, N, STEP, DELAY, HOLD = 168, 7, 6, 1, 24
EXIT = DELAY + HOLD
INTERVAL = (EXIT//STEP + 1)*STEP


def schedule(hours, skipped=(), early=None):
    """Greedy nonoverlap on equal, scheduled durations. Synthetic overrides only."""
    last, count = -1, 0
    for decision in range(0, hours, STEP):
        if decision in skipped or decision <= last or decision + EXIT >= hours:
            continue
        last = decision + (early or {}).get(decision, EXIT)
        assert decision+DELAY <= last <= decision+EXIT
        count += 1
    return count, last


def describe(hours):
    reviews = range(0, hours, STEP)
    eligible = [t for t in reviews if t+EXIT < hours]
    count, last = schedule(hours)
    assert count == max(0, (hours-EXIT-1)//INTERVAL+1)
    by_feed = {code:dict(names=N, warmup_rows=N*PRIOR, study_rows=N*hours,
                         all_rows=N*(hours+PRIOR), reviews=len(reviews), maximum_scheduled=count)
               for code in ('DA','DB')}
    return dict(study_hours=hours, warmup_hours=PRIOR, hours_per_name=hours+PRIOR, feeds=by_feed,
                required_rows_per_feed=N*(hours+PRIOR),
                required_rows_two_feeds=2*N*(hours+PRIOR),
                reviews=len(reviews), calendar_eligible=len(eligible),
                too_late=len(reviews)-len(eligible), last_eligible_review_offset=eligible[-1],
                max_scheduled_sales=count, last_sale_of_greedy_path_offset=last)


def clocks(start, days):
    assert start.tzinfo == UTC and not (start.minute or start.second or start.microsecond)
    assert start.hour % STEP == 0
    d = start + timedelta(hours=PRIOR)
    def label(offset):
        return (d + timedelta(hours=offset)).strftime('%Y-%m-%dT%H:%MZ')
    events = {
        'first_warmup_open': -PRIOR, 'last_warmup_open': -1, 'first_review':0,
        'first_possible_entry':DELAY, 'first_possible_stop_hour':DELAY,
        'first_scheduled_sale':EXIT, 'next_review_after_scheduled_sale':INTERVAL,
        'actual_exclusive_cutoff':days*24,
    }
    if days*24 > 99*INTERVAL+EXIT:
        events.update(review_100=99*INTERVAL, entry_100=99*INTERVAL+DELAY,
                      scheduled_sale_100=99*INTERVAL+EXIT,
                      earliest_exclusive_end_hour=99*INTERVAL+EXIT+1,
                      first_whole_day_cutoff=125*24)
    assert label(days*24) == '2026-12-01T00:00Z'
    return {key:label(i) for key,i in events.items()}


def main():
    for key, expected in PINS.items():
        path = LAB/key
        assert path.resolve() == path and path.is_relative_to(LAB)
        assert path.name == 'Plan.md' and sha256(path.read_bytes()).hexdigest() == expected
    target = 99*INTERVAL+EXIT+1
    checks = {
        'sale_on_exclusive_end_blocked': schedule(EXIT)[0] == 0,
        'one_hour_margin_allowed': schedule(EXIT+1) == (1,25),
        'must_skip_decision_24': schedule(55) == (1,25),
        'second_decision_30_allowed': schedule(56) == (2,55),
        'sale_hour_reentry_blocked': schedule(32,early={0:6}) == (1,6),
        'stop_can_free_an_earlier_review': schedule(32,early={0:1}) == (2,31),
        'blank_first_slot_loses_target_at_minimum': schedule(target,skipped=(0,))[0] == 99,
        'one_hour_short_of_target': schedule(target-1)[0] == 99,
        'exact_target': schedule(target) == (100,2995),
        'whole_days': schedule(124*24)[0] == 99 and schedule(125*24)[0] == 100,
        'matched_487_days': describe(487*24)['max_scheduled_sales'] == 389,
        'overlapping_122_days': describe(122*24)['max_scheduled_sales'] == 97,
    }
    assert all(checks.values())
    return dict(task='PIP-383', item='08', owner='dip', input_sha256_relative_to_lab=PINS,
        scope='Capacity only. Historical clocks illustrate offsets. Neither period supplies new evidence.',
        feed_labels={'DA':'KuCoin','DB':'Binance'},
        ordinary_sale_spacing_hours=INTERVAL, target_scheduled_sales=100,
        fresh_100=describe(target), full_487_days=describe(487*24),
        overlap_122_days=describe(122*24), whole_days_including_fresh_warmup=(target+PRIOR+23)//24,
        historical_clock_examples_utc={'full':clocks(datetime(2025,7,25,tzinfo=UTC),487),
                                       'restart':clocks(datetime(2026,7,25,tzinfo=UTC),122)},
        integrity=[
            'Freeze the seven identities, feeds, selectors, controls, sizing, costs, cutoff and failure criteria before new hours.',
            'Use the first 00/06/12/18 UTC review after 168 new completed hours per name and feed. Grid alignment may add time.',
            'Keep opening, publication, receipt and decision times distinct. Seal raw data, rules and method hashes.',
            'Verify unique strictly ordered UTC hours and finite positive price, volume and turnover fields with valid OHLC bounds.',
            'Withhold missing, invalid or late inputs, marks or exits. No fills across gaps. Preserve unresolved debit.',
            'Use D-168 through D-1 on the same feed only. Recheck feasibility at the last close and D+1 opening.',
            'Require size-specific quotes, usable quantity, fees, tick and lot constraints, entry and sale eligibility before claiming feasibility.',
            'A stop may free a slot earlier. Every decision still requires D+25 before the cutoff. Blanks, refusals and gaps can prevent 100 sales.',
            'Reproduce each feed independently. Never pool duplicate dates, fees or restart paths as additional observations.',
        ], checks=checks)


if __name__ == '__main__':
    print(json.dumps(main(), sort_keys=True, indent=2))
