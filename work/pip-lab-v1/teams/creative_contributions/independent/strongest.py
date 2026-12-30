"""Post-result independent QQQ reconstruction using a single share ledger."""
from collections import defaultdict
from decimal import Decimal as D, getcontext, ROUND_FLOOR
from pathlib import Path
from hashlib import sha256
import sys, csv, json

assert sys.version_info[:2]==(3,12)
getcontext().prec=42
HERE = Path(__file__).resolve().parent
P = HERE.parent
QUOTES = HERE.parents[2]/'multi_asset/Adjusted.csv'
TOL = D('1e-7')
RATE = D('0.0005')
PAY = D(2000)
CAPITAL = D(40000)
TARGET = D(4000)
ZERO = D(0)

def sha(f):
    return sha256(f.read_bytes()).hexdigest()

def quotes():
    assert sha(QUOTES)=='09b77a43578810f98ed6a2a7c73814d2bd8acd134175140bf610f6c430e95c58'
    table = defaultdict(list)
    with QUOTES.open(encoding='ascii') as f:
        for row in csv.DictReader(f):
            month=row['Date'][:7]
            if '2017-01'<=month<='2026-06':
                table[month].append((row['Date'],D(row['QQQ'])))
    assert len(table)==114 and list(table)==sorted(table)
    assert all(len(days)>15 and min(p for _,p in days)>0 for days in table.values())
    return table

def simulate(data, disabled):
    wallet = initial = prior = CAPITAL
    units = waiting = ZERO
    prev_sale = False
    tape = []
    for n,(mo,days) in enumerate(data.items(),1):
        buy = sale = ''
        fees = ZERO
        fee1 = D(1)
        eligible = mo not in disabled
        if not eligible and units:
            sale,px=days[0]
            fees += fee1+units*px*RATE
            wallet += units*px-fees
            units = ZERO
        if eligible and wallet>=25:
            buy,px = days[3 if prev_sale else 0]
            gross = (wallet-fee1)/(1+RATE)
            units += gross/px
            fees += fee1+gross*RATE
            wallet = ZERO
        nav = wallet
        if units:
            nav += units*days[-1][1]*(1-RATE)-fee1
        increase = nav-prior
        active = n>60
        deposit = ZERO if active else PAY
        take_home = PAY-deposit
        initial += deposit
        prev_sale = False
        if active and units:
            assert not sale
            sale,px = days[-1]
            sell_fee = fee1+units*px*RATE
            wallet += units*px-sell_fee
            fees += sell_fee
            units = ZERO
            prev_sale = True
            assert abs(wallet-nav)<TOL
        outgoing = min(TARGET-take_home,max(ZERO,wallet-initial)).quantize(D('0.01'),rounding=ROUND_FLOOR) if active else ZERO
        wallet += deposit-outgoing
        end = nav+deposit-outgoing
        due = TARGET if active else ZERO
        assert abs(end+outgoing-deposit-prior-increase)<TOL
        assert not outgoing or wallet>=initial
        tape.append(dict(scenario='cash_block' if disabled else 'original',month=mo,
                         target='QQQ' if eligible else 'cash',buy_day=buy,sale_day=sale,
                         opening=prior,fees=fees,gain=increase,deposit=deposit,supplied=initial,
                         earned_spent=take_home,earmarked=outgoing,released=waiting,
                         release_day=days[3][0] if waiting else '',ending=end,
                         allocation_gap=max(ZERO,due-take_home-outgoing),
                         cash_gap=max(ZERO,due-take_home-waiting)))
        waiting=outgoing
        prior=end
    assert not units and abs(wallet-prior)<TOL
    return tape

def total(rows,key):
    return sum((r[key] for r in rows),ZERO)

def describe(rows):
    sums = {k:total(rows,k) for k in ('deposit','earned_spent','gain','earmarked','released','fees',
                                     'allocation_gap','cash_gap')}
    gain = sums['gain']
    booked = sums['earmarked']
    released = sums['released']
    pending = rows[-1]['earmarked']
    principal = rows[-1]['supplied']
    capital = rows[-1]['ending']
    earned = sums['earned_spent']
    spent = released+earned
    assert booked==released+pending
    assert sums['deposit']+earned==PAY*len(rows) and principal==CAPITAL+sums['deposit']
    assert abs(capital+booked-principal-gain)<TOL
    assert abs(capital+pending+spent-CAPITAL-PAY*len(rows)-gain)<TOL
    assert spent+sums['cash_gap']==TARGET*54
    assert booked+earned+sums['allocation_gap']==TARGET*54
    return dict(**sums,principal=principal,ending=capital,pending=pending,
                total_take_home=PAY*len(rows),cash_available=spent,monthly_gain=gain/len(rows),
                spending_gain=total(rows[60:],'gain'),opening_spending=rows[60]['opening'],
                full_allocations=sum(r['allocation_gap']==0 for r in rows[60:]),
                full_releases_with_income=sum(r['cash_gap']==0 for r in rows[60:]),
                earned_full_gap=sum(r['gain']+r['earned_spent']>=TARGET for r in rows[60:]),
                loss_months=sum(r['gain']<0 for r in rows),
                buys=sum(bool(r['buy_day']) for r in rows),sales=sum(bool(r['sale_day']) for r in rows))

def window(row):
    return dict(start=row[0]['month'],end=row[-1]['month'],signed_gain=total(row,'gain'),
                losing_months=sum(r['gain']<0 for r in row),earmarked=total(row,'earmarked'),
                opening=row[0]['opening'],closing=row[-1]['ending'],deposits=total(row,'deposit'))

def out_csv(name,rows):
    with (HERE/name).open('w',newline='',encoding='ascii') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)

def select(path):
    with path.open(encoding='ascii',newline='') as f:
        return [row for row in csv.DictReader(f) if row['start']=='2017-01' and row['strategy']=='qqq'
                and row['contribution']=='2000' and row['cost']=='standard' and row['mode']=='hybrid']

if __name__=='__main__':
    assert sha(HERE/'Strongest-Plan.md')=='ce78aef4fdaf4faad2aaf284d59b9197eb522b54f5b7c72b21093865267768d3'
    data=quotes()
    actual=simulate(data,set())
    baseline=describe(actual)
    windows=[window(actual[i:i+12]) for i in range(103)]
    years=[w for w in windows if w['start'].endswith('-01')]
    assert len(years)==9
    peak=max(windows,key=lambda w:w['signed_gain'])
    best_year=max(years,key=lambda w:w['signed_gain'])
    omitted={s for s in data if peak['start']<=s<=peak['end']}
    assert len(omitted)==12
    skipped=simulate(data,omitted)
    challenge=describe(skipped)
    overlap=[r for r in skipped if r['month'] in omitted]
    remainder=baseline['gain']-peak['signed_gain']
    assert abs(remainder-sum(x['gain'] for x in actual if x['month'] not in omitted))<TOL
    # Compare only after both independent ledgers and the selection are complete.
    [archive] = select(HERE/'Rebuilt.csv')
    for left,right in (('gain','gain'),('ending','final_cash'),('earmarked','allocated'),
                       ('released','available'),('cash_gap','available_gap'),('fees','fees')):
        v = D(archive[right])-(D(archive['external_spent']) if right=='available' else ZERO)
        assert abs(baseline[left]-v)<TOL
    high = ZERO
    for seen,prior in zip(actual,select(P/'Months.csv'),strict=True):
        assert seen['month']==prior['month'] and seen['release_day']==prior['release_day']
        for value,col in (('gain','gain'),('ending','closing'),('fees','fees'),
                          ('earmarked','allocated'),('released','released'),('deposit','deposit')):
            high=max(high,abs(seen[value]-D(prior[col])))
    assert high<TOL
    out_csv('StrongestMonths.csv',actual+skipped)
    out_csv('StrongestWindows.csv',windows)
    result = dict(original=baseline,rolling=peak,calendar=best_year,mechanical_gain=remainder,
                  mechanical_avg114=remainder/114,mechanical_avg102=remainder/102,
                  cash_replay=challenge,cash_block=window(overlap),
                  path_difference=challenge['gain']-remainder,
                  prior_max_difference=high,
                  sha256={f:sha(HERE/f) for f in ('Strongest-Plan.md','strongest.py','StrongestMonths.csv',
                                                  'StrongestWindows.csv','Rebuilt.csv','../Months.csv')},
                  price_sha256=sha(QUOTES))
    (HERE/'Strongest.json').write_text(json.dumps(result,indent=2,default=str)+'\n',encoding='ascii')
    print(json.dumps(result,indent=2,default=str))
