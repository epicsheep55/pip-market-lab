"""Independent PIP-166 replay. No scoring implementation or published results imported."""
from csv import reader
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from fractions import Fraction as Q
from hashlib import sha256
from math import prod
from pathlib import Path
import json
import re
import sys

HERE = Path(__file__).resolve().parent
CSV = HERE.parents[1]/'beebots'/'beebots-30-days-hourly.csv'
PINS = {
    CSV: 'c386975811f3778b38692fc05649b710bef02dc04eab9f31fde84c99f8b04308',
    HERE.parent/'Plan.md': '2c68fe94b54373419fd2361ba80fb1e10ce0dfec937b0d9532c67bc016887764',
    HERE/'Scope.md': 'f58a03796731a4c02c68560f0085db300ad8f60e1c377c4b8a6a7a6495a320c7'
}
FIRST = datetime(2026, 9, 25, 17, tzinfo=UTC)
HOUR = timedelta(hours=1)
WEEK = timedelta(days=7)
NAMES = ('breezy', 'bizzy', 'boozy')
SERIES = ('primary', 'forced', 'equal', 'cash') + NAMES
ZERO = Q(0)


def check(test, reason):
    if not test:
        raise ValueError(reason)


def fmt(t):
    return t.strftime('%Y-%m-%dT%H:%MZ')


def cents(value):
    check(re.fullmatch(r'[0-9]+(?:\.[0-9]{1,2})?', value) and Decimal(value)>0, 'invalid cents')
    return int(100*Decimal(value))


def marks():
    for file, pin in PINS.items():
        check(sha256(file.read_bytes()).hexdigest() == pin, 'changed ' + file.name)
    rows = reader(CSV.read_text(encoding='ascii').splitlines(), strict=True)
    check(next(rows) == ['hour_utc']+[s+'_usd' for s in (*NAMES, 'total')], 'columns')
    readings, last = {}, FIRST-HOUR
    for line in rows:
        check(len(line) == 5, 'width')
        t = datetime.strptime(line[0], '%Y-%m-%dT%H:00Z').replace(tzinfo=UTC)
        check(t > last and line[0] == fmt(t), 'time order')
        accounts = tuple(map(cents, line[1:]))
        readings[t] = accounts[:3]   # Validate total syntax, never use it to rank or weight.
        last = t
    check(min(readings) == FIRST and last == FIRST+720*HOUR, 'endpoints')
    return readings


def gaps(book, start, end):
    return [fmt(start+h*HOUR) for h in range((end-start)//HOUR+1) if start+h*HOUR not in book]


def ratios(book, start, end):
    if start not in book or end not in book:
        return None
    return {key: Q(b-a, a) for key, a, b in zip(NAMES, book[start], book[end], strict=True)}


def highest(values):
    if values is None:
        return None
    # max keeps the first tied contender, in the fixed CSV order.
    return max(NAMES, key=values.get)


def decide(book, time):
    prior = {key: val for key, val in book.items() if key <= time}
    ranks = ratios(prior, time-WEEK, time)
    leader = highest(ranks)
    chosen = None if leader is None else leader if ranks[leader] > 0 else 'cash'
    return leader, chosen, ranks


def window(book, start):
    end = start+WEEK
    missing = gaps(book, start, end)
    return dict(start_utc=fmt(start), end_utc=fmt(end), start_cents=book.get(start), end_cents=book.get(end),
                missing_count=len(missing), absent_utc=missing, continuous=not missing)


def measure(book, time):
    leader, choice, prior = decide(book, time)
    opening = time+HOUR
    next_week = ratios(book, opening, opening+WEEK)
    getter = lambda owner: ZERO if owner == 'cash' else (next_week or {}).get(owner)
    values = {s: getter(s) for s in (*NAMES, 'cash')}
    values.update(primary=getter(choice), forced=getter(leader),
                  equal=sum(next_week.values(), ZERO)/3 if next_week else None)
    after = highest(next_week)
    ranking, result = window(book, time-WEEK), window(book, opening)
    retained = leader == after if leader and after else None
    return dict(decision_utc=fmt(time), ranking=ranking, observation=result, prior=prior,
                leader=leader, choice=choice, after=after, retained=retained, returns=values,
                both_ranges_continuous=ranking['continuous'] and result['continuous'])


def compound(windows, name):
    series = [week['returns'][name] for week in windows]
    if not series or None in series:
        return None
    return 8*prod((1+r for r in series), start=Q(1))


def prefix(rows):
    first_incomplete = next((i for i, w in enumerate(rows)
                             if any(w['returns'][s] is None for s in ('primary', 'forced', 'equal'))),len(rows))
    return rows[:first_incomplete]


def series_summary(windows):
    final = {s: compound(windows, s) for s in SERIES}
    verdict = None if any(final[s] is None for s in ('primary','cash','equal')) else (
        final['primary'] > max(final['cash'], final['equal']))
    return dict(weeks=len(windows), end_usd=final, primary_beats_equal_and_cash=verdict)


def artificial():
    t = FIRST+WEEK
    values = {FIRST+i*HOUR: (100, 100, 100) for i in range(338)}
    values[t] = (110, 220, 220)
    values[t+HOUR] = (200, 110, 100)
    values[t+WEEK] = (350, 500, 120)
    values[t+WEEK+HOUR] = (150, 121, 150)
    base = measure(values,t)
    def missing(mark):
        return measure({k: v for k,v in values.items() if k != mark}, t)
    losers = measure({**values, t: (99, 55, 60)}, t)
    flat = measure({**values, t: (99, 100, 99)}, t)
    hole = missing(t+2*HOUR)
    no_sale = missing(t+WEEK+HOUR)
    short = measure({**{k:v for k,v in values.items() if k != t+WEEK+HOUR}, t: (99, 55, 60)}, t)
    new = measure({**values, t+WEEK+HOUR: (999, 1, 1)}, t)
    cases = dict(
        equal_leaders_select_earlier_column=base['choice']=='bizzy',
        all_losers=losers['choice']=='cash' and losers['leader']=='breezy',
        flat_leader=flat['choice']=='cash',
        missing_ranking_open=missing(FIRST)['choice'] is None,
        missing_ranking_close=missing(t)['choice'] is None,
        missing_delayed_open=missing(t+HOUR)['returns']['primary'] is None,
        missing_delayed_close=no_sale['returns']['primary'] is None and no_sale['retained'] is None,
        cash_known_on_missing_close=short['returns']['primary']==ZERO and short['returns']['equal'] is None,
        interior_gap=not hole['both_ranges_continuous'] and hole['returns']==base['returns'],
        future_change_leaves_choice_fixed=base['choice']==new['choice'] and base['after']!=new['after'],
        lagged_endpoints=base['returns']['primary']==Q(1,10),
        do_not_restart_after_gap=len(prefix([base,no_sale,new]))==1,
        weekly_reset=compound([base,base],'equal')==8*(1+(Q(-1,4)+Q(1,10)+Q(1,2))/3)**2)
    check(all(cases.values()), cases)
    return cases


def encode(x):
    if not isinstance(x, Q):
        raise TypeError('expected rational')
    return dict(numerator=x.numerator,denominator=x.denominator,
                approx=format(Decimal(x.numerator)/Decimal(x.denominator),'.12f'))


def report():
    check(sys.version_info[:2] == (3,12), 'requires Python 3.12')
    book = marks()
    decisions = [datetime(2026,10,d,17,tzinfo=UTC) for d in (2,9,16)]
    check(decisions == [FIRST+j*WEEK for j in (1,2,3)],'calendar')
    weeks = [measure(book, d) for d in decisions]
    for d, w in zip(decisions, weeks):
        mutated = {k: v if k<=d else (7, 14, 21) for k,v in book.items()}
        check(decide(mutated,d) == (w['leader'],w['choice'],w['prior']), 'future dependence')
    shared = prefix(weeks)
    eligible = [w['decision_utc'] for w in weeks if w['both_ranges_continuous']]
    retention = [w['retained'] for w in weeks]
    for w in weeks:
        w['return_pct'] = {key: None if val is None else 100*val for key,val in w['returns'].items()}
    return dict(inputs={k.name:v for k,v in PINS.items()}, implementation_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                units='Raw endpoint cents ordered breezy, bizzy, boozy. Changes are fractions except return_pct. Scaled final amounts in illustrative dollars.',
                first=fmt(min(book)), last=fmt(max(book)), observed=len(book), expected=721,
                missing_utc=gaps(book,min(book),max(book)), tail_hours=(max(book)-decisions[-1]-WEEK-HOUR)//HOUR,
                weeks=weeks, continuous_both=eligible,
                leadership=dict(retained=retention.count(True), displaced=retention.count(False),
                                unresolved=retention.count(None)),
                common_prefix=series_summary(shared),
                common_path=[series_summary(shared[:i]) for i in range(1,len(shared)+1)],
                whole_schedule=series_summary(weeks), synthetic_checks=artificial(),
                later_marks_replaced_for_all_three_decisions=True,
                scope='Retrospective mark changes only. No executable prices, attribution, or trading authority.')


if __name__ == '__main__':
    result = report()
    raw = (json.dumps(result,default=encode,indent=2,sort_keys=True)+'\n').encode()
    output = HERE/'Independent.json'
    if not output.exists():
        with output.open('xb') as file:
            file.write(raw)
    check(raw == output.read_bytes(), 'changed independent result')
    for week in result['weeks']:
        print(week['decision_utc'],week['leader'],week['choice'],week['after'],
              week['ranking']['missing_count'],week['observation']['missing_count'],
              {k:str(v) for k,v in week['returns'].items()})
    for key in ('common_prefix','whole_schedule'):
        print(key, {k:float(v) if v is not None else None for k,v in result[key]['end_usd'].items()})
