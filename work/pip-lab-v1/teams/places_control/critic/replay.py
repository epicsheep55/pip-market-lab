"""Independent, offline PIP-174 check. Run with Python 3.12 and -B."""
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta, datetime, UTC
from fractions import Fraction as Q
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[2] / 'three_places'
SYMS = 'ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP'.split()
PERIODS = {'early': (date(2020,1,1), date(2023,12,31)),
           'later': (date(2024,1,1), date(2026,11,30))}
RATES = {'standard': (Q(499, 500), 6_200), 'stress': (Q(199, 200), 12_400)}
CAPITAL = 8_000_000
LOT = 620_000
DAY = timedelta(days=1)
PHASE = {'gap': 0, 'rank': 1, 'stop': 3, 'end': 4}
OPEN = {'gap', 'rank'}


def check(test, message):
    if not test:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def records(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


def save(path, rows):
    with path.open('w', encoding='utf-8', newline='') as f:
        stream = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator='\n')
        stream.writeheader()
        stream.writerows(rows)


@dataclass(frozen=True)
class Bar:
    opening: Q
    low: Q
    close: Q


def read_bars(rows):
    prices = {}
    expected = date(2019, 11, 1)
    for row in rows:
        day = date.fromisoformat(row['date'])
        check(day == expected, f'Unexpected day {day} vs {expected}')
        o,h,l,c = (Q(row[key]) for key in ('open','high','low','close'))
        check(0 < l <= min(o,c) <= max(o,c) <= h, f'Invalid OHLC {day}')
        if 'volume' in row:
            check(Q(row['volume']) > 0, f'No volume {day}')
        prices[day] = Bar(o,l,c)
        expected += DAY
    check(expected == date(2026,12,1), f'Panel terminated before {expected}')
    return prices


@dataclass(frozen=True)
class Lot:
    ticker: str
    start: date
    end: date
    reason: str
    net: int


def sales(rows):
    out = {(w, c): [] for w in PERIODS for c in RATES}
    for row in rows:
        if row['mode'] != 'Keep' or row['excluded']:
            continue
        w,c = row['window'],row['cost']
        lo, hi = PERIODS[w]
        start, end = (date.fromisoformat(row[x]) for x in ('entry','exit'))
        reason, name = row['reason'], row['ticker']
        check(lo <= start <= end <= hi and start.weekday()==0 and (hi-start).days >= 6,
              f'Out of window {start} {end}')
        check(name in SYMS and int(row['stake']) == LOT and reason in PHASE, f'Invalid lot {row}')
        check(reason != 'rank' or (end.weekday()==0 and (hi-end).days >= 6), f'Bad rank date {end}')
        check(reason != 'end' or end==hi, f'Bad final date {end}')
        check(reason not in OPEN or end > start, f'Opening exit on new holding {end}')
        out[w,c].append(Lot(name, start, end, reason, int(row['net'])))
    return out


def cash_test(lots, cost):
    # Only tests the original lots present in the ledger. No financing inferred for replacements.
    debit = LOT + RATES[cost][1]
    events, sold = [], set()
    for lot in lots:
        events += [(lot.start, 2, lot.ticker, lot), (lot.end, PHASE[lot.reason], lot.ticker, lot)]
        if lot.reason in OPEN:
            sold.add((lot.end,lot.ticker))
    available = settled = minimum = CAPITAL
    active = {}
    max_slots = 0
    for day,phase,ticker,lot in sorted(events, key=lambda e:e[:3]):
        if phase==2:
            check((day,ticker) not in sold and ticker not in active, f'Repeated {ticker} at {day}')
            check(len(active) < 3 and available >= debit and debit <= 820_000 and settled >= 10*debit,
                  f'Unaffordable or occupied {day}')
            available -= debit
            active[ticker] = lot
            max_slots = max(max_slots,len(active))
            minimum = min(available, minimum)
        else:
            check(active.pop(ticker) == lot, f'Inconsistent sale {lot}')
            available += debit + lot.net
            settled += lot.net
        check(available + len(active)*debit == settled, 'Cash conservation')
    check(not active and available == CAPITAL + sum(l.net for l in lots), 'Unclosed holdings')
    return dict(peak_slots=max_slots, minimum_idle=minimum, final_cash=available)


@dataclass(frozen=True)
class Exit:
    day: date
    reason: str
    net: int


def net_return(ratio, cost):
    factor, fixed = RATES[cost]
    return (LOT * ratio * factor**2).__floor__() - LOT - fixed


def resolve(prices, lot, cost):
    entry = prices[lot.start].opening
    threshold = entry * Q(17,20)
    cutoff = lot.end if lot.reason in OPEN else lot.end + DAY
    day = lot.start
    # Only fully included bars can pay a low fill. A final opening sale is handled separately.
    while day < cutoff:
        bar = prices[day]
        if bar.opening <= threshold:
            return Exit(day, 'gap', net_return(bar.opening/entry, cost))
        if bar.low <= threshold:
            return Exit(day, 'stop', net_return(Q(17,20), cost))
        day += DAY
    if lot.reason in OPEN:
        price = prices[lot.end].opening
        return Exit(lot.end, 'gap' if price <= threshold else 'rank', net_return(price/entry, cost))
    return Exit(lot.end, 'end', net_return(prices[lot.end].close/entry, cost))


def rotate(ticker, shift):
    return SYMS[(SYMS.index(ticker)+shift) % len(SYMS)]


def summary(w,c,year,k,pairs):
    # Even if the substitute stops sooner, attribute both to the original's exit year.
    return dict(window=w,cost=c,year=year,shift=k,lots=len(pairs),
                net=sum(x.net for _,x in pairs),
                original=sum(a.net for a,_ in pairs),
                starts=len({a.start for a,_ in pairs}),
                early_dates=sum(x.day < a.end for a,x in pairs),
                earlier_years=sum(x.day.year < a.end.year for a,x in pairs),
                nights=sum((x.day-a.start).days for a,x in pairs),
                original_nights=sum((a.end-a.start).days for a,_ in pairs),
                gap_fills=sum(x.reason=='gap' for _,x in pairs),
                low_fills=sum(x.reason=='stop' for _,x in pairs),
                stop_to_close=sum(a.reason=='stop' and x.reason=='end' for a,x in pairs),
                stop_to_stop_same_day=sum(a.reason=='stop' and x.reason=='stop' and x.day==a.end
                                          for a,x in pairs),
                omit_stop_original=sum(a.net for a,_ in pairs if a.reason!='stop'),
                omit_stop_shifted=sum(x.net for a,x in pairs if a.reason!='stop'))


def analyze(w,c,lots,panel):
    shifts = defaultdict(list)
    effects = Counter()
    lot_leads = []
    check(lots, f'No lots in {w}/{c}')
    for a in lots:
        own = resolve(panel[a.ticker], a, c)
        check(own == Exit(a.end,a.reason,a.net), f'Mismatch {a} vs {own}')
        effect = 0
        for k in range(1,12):
            b = resolve(panel[rotate(a.ticker,k)], a, c)
            shifts[k].append((a,b))
            effect += a.net-b.net
        effects[a.reason] += effect
        lot_leads.append(effect)
    result = []
    lo,hi = PERIODS[w]
    for k,pairs in shifts.items():
        result.append(summary(w,c,'all',k,pairs))
        for year in range(lo.year,hi.year+1):
            result.append(summary(w,c,year,k,[(a,b) for a,b in pairs if a.end.year==year]))
    whole = [r for r in result if r['year']=='all']
    total = sum(lot_leads)
    check(total==sum(r['original']-r['net'] for r in whole), 'Unexplained lead')
    starts = Counter(a.start for a in lots)
    facts = dict(window=w, cost=c, lots=len(lots), starts=len(starts),
                 repeated_start_extras=len(lots)-len(starts),
                 starts_with_multiple_entries=sum(n>1 for n in starts.values()),
                 original_net=sum(a.net for a in lots), original_reasons=dict(Counter(a.reason for a in lots)),
                 original_nights=whole[0]['original_nights'],
                 shifts_beaten=sum(r['original']>r['net'] for r in whole),
                 shifted_net_sum=sum(r['net'] for r in whole),
                 shifted_nights_sum=sum(r['nights'] for r in whole),
                 earlier_exit_count=sum(r['early_dates'] for r in whole),
                 earlier_year_count=sum(r['earlier_years'] for r in whole),
                 stop_to_close_count=sum(r['stop_to_close'] for r in whole),
                 both_touched_same_day=sum(r['stop_to_stop_same_day'] for r in whole),
                 lead_x11=total, contribution_x11=dict(effects),
                 without_low_exits_x11=total-effects['stop'],
                 without_largest_pair_lead_x11=total-max(0,max(lot_leads)),
                 paired_years_ahead=[y for y in range(lo.year,hi.year+1)
                                     if sum(r['original']-r['net'] for r in result if r['year']==y)>0],
                 **cash_test(lots,c))
    return result, facts


def main():
    check(sys.version_info[:2]==(3,12), 'Requires Python 3.12')
    original = SOURCE/'Plan.md'
    freeze = SOURCE/'Freeze.json'
    check(sha(original) == json.loads(freeze.read_text())['sha256'] ==
          'b77e24a5fe446f04fa0a41beba1391f1912fb0221c21f582e38577bc1267042c','Plan changed')
    files = {s: SOURCE/'prices'/f'{s}.csv' for s in SYMS}
    paths = [original,freeze,*files.values(),SOURCE/'Sales.csv']
    receipts = {str(p.relative_to(SOURCE)):sha(p) for p in paths}
    panel = {s: read_bars(records(path)) for s,path in files.items()}
    complete = sales(records(SOURCE/'Sales.csv'))
    summary_rows, findings = [], []
    for (w,c),lots in complete.items():
        rows, facts = analyze(w,c,lots,panel)
        summary_rows.extend(rows)
        findings.append(facts)
    check(all(sha(SOURCE/p)==digest for p,digest in receipts.items()), 'Inputs changed during replay')
    check(len(summary_rows)==198,'Wrong annual or whole window count')
    save(HERE/'Results.csv',summary_rows)
    receipt = dict(utc=datetime.now(UTC).isoformat(),python=sys.version.split()[0],sources=receipts,
                   local={name:sha(HERE/name) for name in ['Plan.md','replay.py','test_replay.py','Results.csv']},
                   bars=sum(map(len,panel.values())), annual_rows=len(summary_rows)-44, whole_rows=44,
                   units='integer microdollars. Divide _x11 differences by 11 for the equal-shift mean.',
                   facts=findings)
    (HERE/'Check.json').write_text(json.dumps(receipt,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(findings,indent=2))


if __name__=='__main__':
    main()
