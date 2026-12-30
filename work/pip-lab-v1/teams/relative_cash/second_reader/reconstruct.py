"""PIP-182 calendar replay with exact-price integers, no imported account code."""
from collections import Counter
from datetime import date
from fractions import Fraction
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel import DAY, HERE, NAMES, ORIGINAL, SOURCE, calendar, check, panel, pinned, runtime, save, sha

FROZEN = '7c3831741b5e8d58118f4bc4a5eea9b7eef4b17f8f3da381580f396c70abc1ab'
PERIODS = {'early': (date(2020, 1, 1), date(2023, 12, 31)),
           'later': (date(2024, 1, 1), date(2026, 11, 30))}
CONTROLS = ('Hold', 'Cash', 'Keep')
STRATEGIES = ('Keep', 'Absolute', 'Relative')
REFERENCE = ('BTC', 'ETH', 'BNB')
CASES = {'standard': (20, 3100), 'stress': (50, 6200)}
START, ORDER = 8_000_000, 620_000


def calendar_signal(market, d):
    late, early = d - 2 * DAY, d - 30 * DAY
    growth = {s: Fraction(market[late][s].c, market[early][s].c) - 1 for s in NAMES}
    ranking = sorted(NAMES, key=lambda s: (-growth[s], s))
    reference = sum(growth[s] for s in REFERENCE) / 3
    rising = [s for s in ranking if growth[s] > 0]
    return dict(known_close=str(late), baseline=str(early), positive=len(rising),
                top3=' '.join(rising[:3]), ranking=ranking,
                returns={s: str(growth[s]) for s in ranking}, mean=str(reference))


def why_exit(policy, signal, s):
    value = Fraction(signal['returns'][s])
    if policy == 'Keep':
        return 'rank' if value <= 0 or s not in signal['ranking'][:5] else None
    if value <= 0:
        return 'nonpositive'
    if policy == 'Relative' and value <= Fraction(signal['mean']):
        return 'benchmark'
    return None


class Account:
    def __init__(self, window, case, strategy):
        self.policy = strategy
        self.labels = {'window': window, 'cost': case, 'mode': strategy, 'excluded': ''}
        self.bps, self.fee = CASES[case]
        self.reserve = ORDER + 2 * self.fee
        self.wallet = START
        self.owned = {}
        self.sales, self.declined, self.daily, self.weeks, self.purchases = [], [], [], [], []
        self.principal = START
        self.peak = START
        self.day = None

    def buy(self, s, price):
        check(s not in self.owned and len(self.owned) < 3)
        limit = min(820000, self.principal // 10)
        if min(limit, self.wallet) < self.reserve:
            self.declined.append(dict(date=str(self.day), ticker=s, free=self.wallet,
                                      settled=self.principal, required=self.reserve, limit=limit))
            return False
        self.wallet -= self.reserve
        self.owned[s] = (self.day, price)
        self.purchases.append(dict(day=str(self.day), ticker=s, price_units=price, reserve=self.reserve,
                                   limit=limit, cash_left=self.wallet, settled=self.principal))
        return True

    def proceeds(self, multiplier):
        return ORDER * multiplier.numerator * (10000-self.bps)**2 // (multiplier.denominator * 10**8)

    def sell(self, s, why, price):
        when, entry = self.owned.pop(s)
        if why == 'stop':
            ratio = Fraction(17, 20)
        else:
            ratio = Fraction(price, entry)
        gross = ORDER * ratio.numerator // ratio.denominator - ORDER
        credit = self.proceeds(ratio)
        net = credit - self.reserve
        self.wallet += credit
        self.principal += net
        check(self.wallet + len(self.owned)*self.reserve == self.principal)
        self.sales.append(dict(ticker=s, entry=str(when), exit=str(self.day), reason=why, stake=ORDER,
                               gross=gross, net=net, cash=self.wallet, costs=gross-net,
                               fixed=2*self.fee, credit=credit, realized=self.principal,
                               sequence=len(self.sales)+1, elapsed=(self.day-when).days,
                               ratio=str(ratio), price_units=entry))

    def scheduled(self, today, signal, sold):
        before = sorted(self.owned)
        for s in before:
            reason = why_exit(self.policy, signal, s)
            if reason:
                self.sell(s, reason, today[s].o)
                sold.add(s)
        past_fifth = {s: str(entry[0]) for s, entry in self.owned.items()
                      if s not in signal['ranking'][:5]}
        qualified = [s for s in signal['ranking'][:3] if why_exit(self.policy, signal, s) is None]
        purchases, blocks = [], {}
        for sym in signal['ranking'][:3]:
            if signal['positive'] < 6:
                blocks[sym] = 'breadth'
            elif sym not in qualified:
                blocks[sym] = 'threshold'
            elif sym in self.owned:
                blocks[sym] = 'existing'
            elif sym in sold:
                blocks[sym] = 'sold'
            elif len(self.owned) == 3:
                blocks[sym] = 'filled'
            elif self.buy(sym, today[sym].o):
                purchases.append(sym)
            else:
                blocks[sym] = 'funding'
        self.weeks.append(dict(date=str(self.day), known_close=signal['known_close'],
                               positive=signal['positive'], top3=signal['top3'],
                               open_after=' '.join(sorted(self.owned)), after_gaps=before,
                               past_fifth=past_fifth, qualifies=qualified, blocked=blocks,
                               buys=purchases, sold=sorted(sold)))

    def step(self, d, today, signal, first, last):
        self.day = d
        if self.policy == 'Hold' and d == first:
            for s in REFERENCE:
                check(self.buy(s, today[s].o))
        if self.policy in STRATEGIES:
            sold = set()
            for s in sorted(self.owned):
                if today[s].o * 20 <= self.owned[s][1] * 17:
                    self.sell(s, 'gap', today[s].o)
                    sold.add(s)
            if signal:
                self.scheduled(today, signal, sold)
        intraday = sorted(self.owned)
        if self.policy in STRATEGIES:
            for s in intraday:
                if today[s].l * 20 <= self.owned[s][1] * 17:
                    self.sell(s, 'stop', None)
        if d == last:
            for s in sorted(self.owned):
                self.sell(s, 'end', today[s].c)
        marked = {s: self.proceeds(Fraction(today[s].c, entry)) for s, (_, entry) in self.owned.items()}
        value = self.wallet + sum(marked.values())
        self.peak = max(self.peak, value)
        check(self.wallet >= 0 and self.wallet + len(self.owned)*self.reserve == self.principal)
        self.daily.append(dict(date=str(d), positions=len(marked), cash=self.wallet,
                               settled=self.principal, equity=value, high=self.peak, draw=self.peak-value,
                               marks=marked, intraday=intraday))

    def summary(self):
        rows = self.daily
        check(not self.owned and len(self.purchases) == len(self.sales))
        check(self.principal == self.wallet == START + sum(x['net'] for x in self.sales))
        low = max(range(len(rows)), key=lambda i: Fraction(rows[i]['draw'], rows[i]['high']))
        record = rows[low]
        peak = next((r['date'] for r in reversed(rows[:low+1]) if r['equity'] == record['high']), rows[0]['date'])
        recovered = None
        if record['draw']:
            recovered = next((r['date'] for r in rows[low+1:] if r['equity'] >= record['high']), None)
        by_name, by_year = Counter(), Counter({r['date'][:4]: 0 for r in rows})
        for sale in self.sales:
            by_name[sale['ticker']] += sale['net']
            by_year[sale['exit'][:4]] += sale['net']
        earnings = self.wallet - START
        check(sum(by_name.values()) == sum(by_year.values()) == earnings)
        retained = [(s, entry) for w in self.weeks for s, entry in w['past_fifth'].items()]
        eligible = sum(len(w['qualifies']) for w in self.weeks if w['positive'] >= 6)
        winner = max(self.sales, key=lambda x: x['net'], default=None)
        return dict(**self.labels, final=self.wallet, net=earnings, sales=len(self.sales),
                    wins=sum(x['net'] > 0 for x in self.sales), best=winner,
                    without_best=earnings-max(0, winner['net'] if winner else 0),
                    without_year=earnings-max([0]+list(by_year.values())),
                    without_asset=earnings-max([0]+list(by_name.values())),
                    per_year=by_year, per_asset=by_name, distinct=len(by_name), peak=self.peak,
                    gross=sum(x['gross'] for x in self.sales), fees=sum(x['costs'] for x in self.sales),
                    credits=sum(x['credit'] for x in self.sales),
                    stops=sum(x['reason'] in ('stop', 'gap') for x in self.sales),
                    gaps=sum(x['reason']=='gap' for x in self.sales),
                    same_day=sum(x['elapsed']==0 for x in self.sales), missing=len(self.owned),
                    drawdown_pct=round(100*record['draw']/record['high'], 9),
                    from_peak=peak, trough=record['date'], recovery=recovered,
                    worst_usd_micro=max(x['draw'] for x in rows),
                    draw_at_pct=record['draw'], rejected=len(self.declined),
                    max_positions=max(len(r['intraday']) for r in rows),
                    lot_days=sum(len(r['intraday']) for r in rows),
                    held_days=sum(bool(r['intraday']) for r in rows),
                    qualified=eligible, weeks=len(self.weeks), retained_lot_weeks=len(retained),
                    retained_weeks=sum(bool(w['past_fifth']) for w in self.weeks),
                    distinct_retained=len(set(retained)))

    def export(self):
        return dict(summary=self.summary(), Sales=self.sales, Daily=self.daily,
                    Decisions=self.weeks, Declined=self.declined, purchases=self.purchases)


def contrast(book, base):
    def index(case):
        rows = case['Sales']
        keyed = {(r['ticker'], r['entry']): r for r in rows}
        check(len(keyed) == len(rows))
        return keyed
    chosen, original = map(index, (book, base))
    totals, n = Counter(), Counter()
    for key in sorted(chosen.keys() | original.keys()):
        a, b = chosen.get(key), original.get(key)
        if a is None:
            kind = 'keep_only'
        elif b is None:
            kind = 'variant_only'
        else:
            kind = 'same' if a['exit'] == b['exit'] else 'later' if a['exit'] > b['exit'] else 'earlier'
        n[kind] += 1
        totals[kind] += (a or {}).get('net', 0) - (b or {}).get('net', 0)
    check(sum(totals.values()) == book['summary']['net'] - base['summary']['net'])
    return {'counts': n, 'net_delta': totals}


def build():
    runtime()
    pinned(HERE.parent / 'Plan.md', FROZEN)
    market = panel()
    data = {'plan': FROZEN, 'source': SOURCE, 'old': ORIGINAL,
            'code': {n: sha((HERE / n).read_bytes()) for n in ['panel.py', 'reconstruct.py', 'Scope.md']}}
    for window, (a, b) in PERIODS.items():
        mondays = {d: calendar_signal(market, d) for d in calendar(a, b) if d.weekday() == 0 and d + 6*DAY <= b}
        first = min(mondays)
        data[window] = {'signals': {str(k): v for k, v in mondays.items()}}
        for case in CASES:
            batch = {}
            for policy in CONTROLS + ('Absolute', 'Relative'):
                acct = Account(window, case, policy)
                for d in calendar(a, b):
                    acct.step(d, market[d], mondays.get(d), first, b)
                batch[policy] = acct.export()
                if policy in ('Absolute', 'Relative'):
                    batch[policy]['contrast'] = contrast(batch[policy], batch['Keep'])
                result = batch[policy]['summary']
                print(window, case, policy, result['final'], result['sales'], result['rejected'])
            data[window][case] = batch
    return data


if __name__ == '__main__':
    print('Independent result', save('Reconstruction.json', build()))
