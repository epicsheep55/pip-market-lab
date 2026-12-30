"""Check the lead's accounts, month records and all paired changes against the sealed replay."""
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import groupby
from arithmetic import (BILL, CALENDAR, MONEY, NAMES, TARGETS, replay, summarize,
                        total, trade)
from basket import Basket, BRIDGE, D, HOME, RATES, TINY, Z, digest, equal, table
from rebuild import save, seal, write


class Check:
    def __init__(self):
        self.rows = Counter()
        self.checked = Counter()
        self.failures = Counter()
        self.columns = {}
        self.worst = defaultdict(lambda: Z)
        self.examples = {}

    def check(self, name, key, actual, calculated, exclude=()):
        assert not (actual.keys()-calculated.keys()-set(exclude)), (name, actual.keys()-calculated.keys())
        cols = tuple(k for k in actual if k not in exclude)
        assert self.columns.setdefault(name, cols) == cols
        self.rows[name] += 1
        self.checked[name] += len(cols)
        for k in cols:
            value = calculated[k]
            seen = actual[k]
            if isinstance(value,D):
                delta = abs(value-D(seen)) if seen else D('Infinity')
                failed = delta > D('0.00001')
                self.worst[name] = max(self.worst[name],delta)
            elif isinstance(value,int) and not isinstance(value,bool):
                failed = not seen or D(seen)!=value
            else:
                failed = str(value)!=seen
            if failed:
                field = name+'.'+k
                self.failures[field] += 1
                self.examples.setdefault(field, dict(key=key,expected=value,observed=seen))

    def finish(self, filename, paths, extra):
        data = dict(rows=self.rows, checked_fields=self.checked, total_fields=sum(self.checked.values()),
                    max_abs_error=self.worst, failures=self.failures, examples=self.examples,
                    tolerance='0.00001 USD, dates and counts exact', checked_columns=self.columns,
                    checksums={p.relative_to(BRIDGE).as_posix():digest(p) for p in paths},
                    detail=extra, passed=not self.failures)
        save(filename, data)
        print(filename, self.rows, self.checked, dict(self.worst), self.failures)
        assert not self.failures, self.examples


def readkey(row):
    return tuple(int(row[n]) if n=='contribution' else row[n] for n in NAMES)


def dates_of(ours):
    if not ours['omit_start']:
        return ()
    return tuple(d for d in CALENDAR if ours['omit_start'] <= d <= ours['omit_end'])


@lru_cache(maxsize=45000)
def observations(ym,fund,cost,cash,units,lag,principal):
    """Second pass for daily dates and counts omitted from the summary-only replay."""
    desired = TARGETS[fund,ym]
    book = Basket(cash,RATES[cost],dict(units))
    sold = book.trim(CALENDAR[ym][0][1],desired)
    buy = 3 if (lag or sold) else 0
    breach = ''
    days = 0
    for j,(day, prices) in enumerate(CALENDAR[ym]):
        if j==buy:
            book.add(prices,desired)
        days += int(bool(book.units))
        if not breach and book.net(prices) < principal - D('.00000001'):
            breach = day
    return days,breach


def expand(key, dates, h):
    start,strategy,cost,pay,policy,shock,omit = key
    base = dict(zip(NAMES,key))
    units,lag,balance,principal = (),False,MONEY,MONEY
    for i,r in enumerate(h):
        ym = r['month']
        fund = 'cash' if ym in dates else strategy
        days,breach = observations(ym,fund,cost,balance,units,lag,principal)
        full = r['n']>60 or (r['n']==59 and policy!='original')
        block = trade(ym,fund,cost,balance,units,lag,'full' if full else 'hold',Z,Z)
        r.update(base, sessions=len(CALENDAR[ym]), invested_days=days, first_breach=breach,
                 low=block.low, high=block.high, buy_session=r['buy_day'], carry_open=r['carry_in'],
                 household_assets=r['assets'], max_below=r['peak_principal_gap'],
                 deadline=CALENDAR[ym][-1][0] if i>=60 else '', requested=r['ask'],
                 rolling_12=total(h[i-11:i+1],'gain') if i>=11 else '')
        units,lag,balance,principal = block.holdings,block.wait,r['portfolio_cash'],r['supplied']
    a = summarize(h)
    spend = h[60:]
    def exposure(records):
        return sum(r['sessions'] * r['exposure'] for r in records) / total(records,'sessions')
    missed = [r['month'] for r in spend if r['gap']]
    out = a | base
    out.update(omit_from=dates[0] if dates else '', omit_to=dates[-1] if dates else '',
               spend_months=len(spend), earned=a['total_earned'], saving_gain=total(h[:60],'gain'),
               phase_gain=a['spending_phase_gain'], phase_12_gain=total(spend[:12],'gain') if len(spend)>=12 else '',
               phase_later_gain=total(spend[12:],'gain') if len(spend)>=12 else '',
               last_gain=a['last_month_gain'],winning_4k=a['months_4k'], losses=a['losing_months'],
               phase_losses=sum(r['gain']<0 for r in spend), best_year=a['best_rolling_gain'],
               worst_year=a['worst_rolling_gain'],max_below=a['max_below_principal'],
               phase_first_breach=next((r['first_breach'] for r in spend if r['first_breach']),''),
               phase_max_below=max(Z,max(r['supplied']-r['low'] for r in spend)),
               exposed=exposure(h),phase_exposed=exposure(spend),month60_exposed=h[59]['exposure'],
               bills=a['bill'],full=a['full_bills'],first_miss=a['first_short'],
               last_miss=missed[-1] if missed else '',misses=' '.join(missed),phase_current=a['full_from_current'],
               first_bill=a['first_paid'], last_bill=a['last_paid'], target_reserve=h[58]['ask'],
               prefunded=a['seeded'],switch_portfolio=a['start_spending_cash'], switch_cash=h[59]['carry'],
               switch_wealth=a['switch_assets'], restocked=a['budget_at_end'],final_wealth=a['final_assets'],
               wealth_change=a['asset_change'], previous_wealth_used=a['opening_wealth_used'],
               portfolio_paid=a['paid']-a['income'], phase_allocated=total(spend,'allocated'),
               phase_released=total(spend,'released'),principal_short=a['principal_gap'],
               principal_ok=a['principal_gap']==0,wealth_ok=a['asset_change']>=0,bills_ok=a['gap']==0,
               reserve_ok=a['budget_at_end']>=BILL, invested_days=sum(r['invested_days'] for r in h))
    return out


def compare():
    seal()
    chk = Check()
    ours = {readkey(r):r for r in table(HOME/'Rebuilt.csv')}
    summaries = {}
    for key, group in groupby(table(BRIDGE/'Months.csv'),readkey):
        dates = dates_of(ours[key])
        h = replay(key,dates)
        assert key not in summaries
        summaries[key] = expand(key,dates,h)
        for lead,ind in zip(group,h,strict=True):
            chk.check('months', key+(ind['month'],),lead,ind,NAMES)
    assert set(summaries)==set(ours) and len(summaries)==1248
    seen = set()
    for lead in table(BRIDGE/'Accounts.csv'):
        key = readkey(lead)
        assert key not in seen
        seen.add(key)
        chk.check('accounts',key,lead,summaries[key],NAMES)
    assert set(summaries)==seen
    comparisons = set()
    for lead in table(BRIDGE/'Changes.csv'):
        key = readkey(lead)
        other = key[:4]+(lead['compared_to'],)+key[5:]
        assert (key,other) not in comparisons
        comparisons.add((key,other))
        a,b = summaries[key],summaries[other]
        out = {name:a[name]-b[name] for name in lead if name not in NAMES+('compared_to','gross_change')}
        out['gross_change'] = out['gain']+out['fees']
        chk.check('changes', key+(other[4],),lead,out,NAMES+('compared_to',))
    assert chk.rows=={'accounts':1248,'months':116928,'changes':900}
    records = []
    for key,a in summaries.items():
        if key[4]!='bridge' or key[-1]!='none':
            continue
        o = summaries[key[:4]+('original',)+key[5:]]
        s = summaries[key[:4]+('sale_only',)+key[5:]]
        sale = s['gain'] - o['gain']
        reserve = a['gain'] - s['gain']
        delta = a['gain'] - o['gain']
        fees = a['fees'] - o['fees']
        equal(sale+reserve,delta)
        equal(delta,a['paid']-o['paid']+a['final_assets']-o['final_assets'])
        records.append(dict(zip(NAMES,key)) | dict(sale_effect=sale,reserve_effect=reserve,
                          net_gain_change=delta,extra_charges=fees,before_charge_change=delta+fees,
                          paid_change=a['paid']-o['paid'],asset_change=a['final_assets']-o['final_assets'],
                          full_change=a['full_bills']-o['full_bills']))
    write('Attribution.csv',records)
    paths = [BRIDGE/n for n in ('Accounts.csv','Months.csv','Changes.csv')] + [
        HOME/n for n in ('Seal.json','Rebuilt.csv','Rebuilt.json','Switch.csv','Attribution.csv','compare.py')]
    chk.finish('Agreement.json',paths,dict(paired_three_way=len(records),keys_excluded=True,
               verified_archived_months=4740,verified_archived_fields=90060))


if __name__=='__main__':
    compare()
