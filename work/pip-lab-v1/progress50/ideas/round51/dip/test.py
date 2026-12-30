"""PIP-403 delayed primary timing challenges. Invented cash and bars, no market input."""
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
ROOT = Path(__file__).resolve().parents[1]
PLAN = '15f38d96dee957f4b878a78446c3dcf5bd43df5e9002d84743064dbda9299060'
PRIMARY = '55e17504ed095cacc04a49acab27173a597b0259801d7b573ef3d85d707a6164'
H = 3600
S = 'BTC'
RULE = dict(minimum='1', maximum='100', step='1', tick='.0001',
            quote_min='.10', quote_max='100', min_funds='.10', quote_step='.001')


def ts(h):
    return datetime.fromtimestamp(h,UTC).strftime('%Y-%m-%dT%H:%MZ')


def gen(d=0, prior='.499', entry='.299', sale='.33'):
    # The close supports one unit, the delayed opening two. Exclude both skipped bars.
    result = {d-H:{'close':D(prior)}}
    for j in range(2,26):
        result[d+j*H] = {'open':D(entry), 'low':D(entry)-D('.001'), 'close':D(entry)}
    result[d+26*H] = {'open':D(sale)}
    return result


class Guard(dict):
    def __init__(self, values, forbidden):
        super().__init__(values)
        self.reads = set()
        self.forbidden = set(forbidden)

    def observe(self,t):
        assert t not in self.forbidden, ('temporal leak',t)
        self.reads.add(t)

    def __contains__(self,t):
        self.observe(t)
        return super().__contains__(t)

    def __getitem__(self,t):
        self.observe(t)
        return super().__getitem__(t)

    def get(self,t,*args):
        self.observe(t)
        return super().get(t,*args)


def main():
    assert sha256((ROOT/'Plan.md').read_bytes()).hexdigest() == PLAN
    primary = ROOT/'retest/primary.py'
    signature = sha256(primary.read_bytes()).hexdigest()
    assert signature == PRIMARY
    p = runpy.run_path(str(primary))
    assert p['H'] == H
    passed = []
    def check(label, truth):
        if not truth:
            raise AssertionError(label)
        passed.append(label)

    def run(book, d=0):
        return p['evaluate'](d,D('.62'),RULE,book,0)

    def ledger(seq, book, start=0, end=60*H):
        before = seq.copy()
        key = 'full','kucoin',0
        quotes = p['Prices']({('kucoin',S):book}, {S:RULE})
        report = p['account'](start,end,key,seq,(D(8),D(8)),quotes)
        assert seq == before
        return report

    valid = p['eligible']
    check('strict boundary excludes exact expiry', not valid(0,26*H))
    check('one additional hour suffices',valid(0,27*H))
    check('shifted review uses actual timestamp',not valid(30*H,56*H) and valid(30*H,57*H))
    for year, count in [(2025,1944),(2026,484)]:
        start, end = [int(datetime(y,m,1,tzinfo=UTC).timestamp()) for y,m in [(year,8),(2026,12)]]
        ds = range(start,end,6*H)
        accepted = [d for d in ds if valid(d,end)]
        check(f'{year} all four November 30 reviews too late',
              len(accepted) == count and accepted == list(ds[:-4])
              and ts(accepted[-1]+26*H) == '2026-11-30T20:00Z')

    base = Guard(gen(), [0,H])
    status, sale = run(base)
    check('missing D and D+1 irrelevant to this appointment',status == 'ok')
    check('exact clock D-1 and D+2 through D+26',
          base.reads == {-H,*range(2*H,27*H,H)})
    check('resized to two units at delayed open',
          sale['units'] == 2 and sale['buy'] == D('.2993') and sale['debit'] == D('.5991986'))
    check('normal sale at delayed 24 hour anniversary',
          sale['entry'] == ts(2*H) and sale['exit'] == ts(26*H) and sale['reason'] == 'time')
    for z in ('.10','.70','100'):
        fake = {'open':D(z),'low':D(z),'close':D(z)}
        altered = {**gen(),0:fake,H:fake}
        check('irrelevant prices at '+z,run(altered) == (status,sale))
    refused = Guard({-H:{'close':D('.70')}}, [0,H,2*H])
    check('size refusal at close stops before opening',
          run(refused) == ('close',None) and refused.reads == {-H})
    refusal = gen(entry='.70')
    refusal[H] = dict(open=D('.499'), low=D('.495'), close=D('.499'))
    check('eligible D+1 never rescues D+2 refusal',run(refusal) == ('open',None))
    for missing in (-1,2):
        bad = gen()
        del bad[missing*H]
        try:
            run(bad)
        except p['Unpriced'] as err:
            check(f'missing label {missing} is unpriced',not err.debit)
        else:
            raise AssertionError('absence misclassified as refusal')

    # One independently priced lot at D=0 and one at D=30. A blank still wins at D=12.
    seq = {d:('' if d == 12*H else S) for d in range(0,60*H,6*H)}
    orders = {**gen(),**gen(30*H)}
    row, trades, reviews, issue = ledger(seq,Guard(orders,[0,H,30*H,31*H]))
    check('blank, occupied and late precedence',
          not issue and [r['status'] for r in reviews] ==
          ['bought','busy','blank','busy','busy','bought','busy','busy','busy','busy'])
    check('no reuse at D+24 while sale scheduled D+26',
          [r['entry'] for r in trades] == [ts(2*H),ts(32*H)])
    check('cash credits only settled units',
          trades[0]['settled'] == D(8)-sale['debit']+sale['credit']
          and trades[1]['settled'] == D(8)+2*sale['net'])
    var = {**orders,0:{'open':D(200)},H:{'open':D('.1')},30*H:{'open':D(1)},31*H:{}}
    check('fixed choices and cash invariant to both skipped bars',
          ledger(seq,var) == (row,trades,reviews,issue))
    same_hour = gen()
    same_hour[6*H]['low'] = D('.24')
    sequence = {d:(S if d in (0,6*H,12*H) else '') for d in range(0,42*H,6*H)}
    _, stopped, rr, problem = ledger(sequence,{**same_hour,**gen(12*H)},end=42*H)
    check('no reentry through the exact sale hour',not problem and stopped[0]['exit'] == ts(6*H)
          and [r['status'] for r in rr[:3]] == ['bought','busy','bought'])
    check('next decision settles original first',stopped[1]['settled'] == D(8)+sum(r['net'] for r in stopped))
    empty = {d:S for d in range(0,24*H,6*H)}
    _, none, rr, problem = ledger(empty,{},end=24*H)
    check('truncated choices touch no price',
          not problem and not none and [r['status'] for r in rr] == ['late']*4)
    for end, wanted in [(26,'late'),(27,'bought')]:
        trace = {d:S for d in range(0,end*H,6*H)}
        _, filled, data, problem = ledger(trace,gen() if end == 27 else {},end=end*H)
        check(f'account clocks at exclusive hour {end}',not problem and data[0]['status'] == wanted
              and len(filled) == int(end == 27))
    _, filled, rr, problem = ledger(seq,gen(30*H),start=30*H)
    check('restart discards prior bookings and cash',
          not problem and rr[0]['decision'] == ts(30*H) and len(filled) == 1
          and filled[0]['settled'] == D(8)+sale['net'])
    # Deliberately deplete available cash via synthetic scheduled openings. At hour
    # 120, using pre-sale idle cash would reject a purchase that fits after settlement.
    # At hour 150, using a constant 62-cent cap would fund an illegal sixth order.
    repeated = {}
    for h in range(0,180,30):
        repeated.update(gen(h*H,sale='.060'))
    picks = {d:S for d in range(0,180*H,6*H)}
    account, funded, logs, problem = ledger(picks,repeated,end=180*H)
    settled = D(8)
    for trade in funded:
        assert trade['cap'] == min(D('.62'),settled/10)
        settled += trade['credit']-trade['debit']
        assert settled == trade['settled']
    check('cap shrinks using settled cash',not problem and len(funded) == 5
          and funded[-1]['cap'] < D('.62') and account['cash'] == settled)
    check('released credit permits fifth order',logs[20]['status'] == 'bought'
          and (funded[3]['settled']-funded[3]['credit'])/10 < sale['debit'] <= funded[4]['cap'])
    check('repeated order is refused at lower opening cap',
          logs[25]['status'] == 'open' and settled/10 < sale['debit'])
    check('missing prior close withholds instead of repricing later',
          ledger(seq,{k:v for k,v in orders.items() if k != -H})[2][0]['status'] == 'missing')
    bad = gen()
    del bad[26*H]
    _, priced, rr, problem = ledger(seq,bad)
    check('missing sale retains debit and stops future funding',
          problem and D(problem['debit']) == sale['debit'] and not priced and len(rr) == 1)

    # Overlapping nominations require a union of hourly records. Active positions
    # can consume the skipped hours of a later nomination in their own right.
    grid = p['coverage']({'kucoin':{0:S,6*H:S,12*H:'',18*H:'ETH'},
                          'binance':{0:'',6*H:S,18*H:S}},44*H)
    first, second = set(gen()), set(gen(6*H))
    check('coverage for separate feeds excludes blank and exact-boundary picks',
          grid == {('kucoin',S):first|second, ('binance',S):second})
    check('a skipped bar of a later review may be a prior holding mark',
          {6*H,7*H} <= grid['kucoin',S] and {6*H,7*H}.isdisjoint(grid['binance',S]))
    records = [dict(feed=f, symbol=s, hour=ts(t), open='1',low='1',close='1')
               for (f,s),hours in grid.items() for t in sorted(hours)]
    check('complete matched grid accepted',sum(map(len,p['market'](records,grid).values())) == len(records))
    for label,partial in [('missing',records[:-1]), ('duplicate',records+[records[0]])]:
        try:
            p['market'](partial,grid)
        except AssertionError:
            check(label+' record blocks coverage',True)
        else:
            raise AssertionError(label+' availability not checked')

    # Same decision at two starting balances. A cache hit on the instrument and time
    # alone would let a lower-cap account reuse the full-size purchase.
    quotes = p['Prices']({('kucoin',S):gen()},{S:RULE})
    info = dict(feed='kucoin',micro=0,symbol=S,decision=ts(0),window='full')
    fresh = quotes.lookup(info,0,D('.62'))
    info['window'] = 'restart'
    hit = quotes.lookup(info,0,D('.62'))
    low = quotes.lookup(info,0,settled/10)
    check('identical appointment and cap reused only at identical terms',
          fresh == ('ok',sale,'computed') and hit == ('ok',sale,'shared_day')
          and low == ('open',None,'computed') and len(quotes.cache) == 2)
    assert sha256(primary.read_bytes()).hexdigest() == signature
    return dict(plan_sha256=PLAN, primary_sha256=signature, synthetic=True, checks=passed, count=len(passed),
                fifth_cap=str(funded[4]['cap']), sixth_cap=str(settled/10), full_debit=str(sale['debit']))


if __name__ == '__main__':
    print(json.dumps(main(), indent=2))
