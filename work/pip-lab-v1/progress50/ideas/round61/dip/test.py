"""PIP-433. Check two-day clocks using only invented histories and orders."""
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

assert __debug__ and sys.version_info[:2] == (3,12)
assert sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
IDEAS = Path(__file__).resolve().parents[2]
PLAN = '036125ec1be1746d63de685d5a8964c9dd6177da53c6505b16b1fa7bbe98f994'
PRIMARY = '71584cd4decf225a8e08fbf2cab9ec154cb0630a291a25e7d302320b8cc68b14'
GATE = '07b458375ed1eb5749756bc5505aa48716ac67ca3d1c7dd2ada403673bed91bb'
CLOCK = '3b515a30dca7f228a1d19731e4e1dea599b077278b920a669d2421f92ceaf58e'
H = 3600
S = 'BTC'
RULE = dict(minimum='1', maximum='100', step='1', tick='.0001',
            quote_min='.10', quote_max='100', min_funds='.10', quote_step='.001')


def verify(rel,pin):
    p = IDEAS/rel
    assert p.resolve() == p and p.is_relative_to(IDEAS)
    assert sha256(p.read_bytes()).hexdigest() == pin,rel
    return p


def iso(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m-%dT%H:%MZ')


def timeline():
    verify('round61/Plan.md',PLAN)
    old = runpy.run_path(str(verify('round47/breadth/gate.py',GATE)))
    cal = runpy.run_path(str(verify('round37/breadth/prepare.py',CLOCK)))
    histories = {s:[D(1)]*168 for s in old['SYMS']}
    for s in ('BNB','SOL','TAO','ETH'):
        histories[s][-2] = D('1.2')
        histories[s][-1] = D('1.1')
    histories[S][-1] = D('1.01')
    anchor = old['evaluate'](histories)
    assert anchor['winner'] == S
    for tail in ([],[None,D('NaN')],[D('1e20'),D('1e-20')]):
        series = {s:[None]+seq+tail for s,seq in histories.items()}
        assert old['evaluate'](cal['windows'](series,169)) == anchor
    dates,labels = cal['DATES'],cal['HOURS']
    for i,d in enumerate(dates):
        window = cal['windows']({'BTC':labels},168+6*i)
        assert window['BTC'] == range(d-168*H,d,H)
    result = {}
    for key,year,total in [('full',2025,1948),('restart',2026,488)]:
        start = int(datetime(year,8,1,tzinfo=UTC).timestamp())
        end = int(datetime(2026,12,1,tzinfo=UTC).timestamp())
        times = range(start,end,6*H)
        assert len(times) == total and dates[-total:] == times
        accepted = [d for d in times if d+49*H < end]
        assert accepted == list(times[:-8])
        d = accepted[-1]
        result[key] = dict(reviews=total, horizon_permits=len(accepted),
            first_history=iso(start-168*H),last_prior=iso(start-H),
            first_entry=iso(start+H),last_review=iso(d),
            last_entry=iso(d+H),last_expiry=iso(d+49*H))
    return result


def tape(offset=0,stop=None):
    prices = {(offset-1)*H:{'close':D('.50')}}
    for h in range(1,49):
        prices[(offset+h)*H] = dict(open=D('.50'),low=D('.48'),close=D('.49'))
        if h == stop:
            prices[(offset+h)*H]['low'] = D('.40')
            return prices
    prices[(offset+49)*H] = {'open':D('.50')}
    return prices


class Watch(dict):
    def __init__(self,source):
        super().__init__(source)
        self.reads = set()
    def __getitem__(self,key):
        assert key in self, ('forbidden hour or field',key)
        self.reads.add(key)
        return super().__getitem__(key)
    def get(self,key,*args):
        return self[key]


def main():
    timing = timeline()
    primary = verify('round61/retest/primary.py',PRIMARY)
    p = runpy.run_path(str(primary))
    assert p['H'] == H
    assert (p['ENTRY'],p['HOLD'],p['EXIT']) == (H,48*H,49*H)
    checks = []
    def test(label,truth):
        assert truth,label
        checks.append(label)
    def evaluate(data):
        return p['evaluate'](0,D('.62'),RULE,data,0)
    def account(start,end,seq,prices):
        original = seq.copy()
        quotes = p['Prices']({('kucoin',S):prices},{S:RULE})
        _,sales,rows,issue = p['account'](start*H,end*H,('full','kucoin',0),
                                          seq,(D(8),D(8)),quotes)
        assert seq == original and not issue
        return sales,[row['status'] for row in rows],[r['decision'] for r in quotes.log]

    test('nomination window ends before each review and future mutations leave sample pick unchanged',
         timing['full']['reviews'] == 1948 and timing['restart']['reviews'] == 488)
    eligible = p['eligible']
    test('exact cutoff excluded',not eligible(0,49*H) and eligible(0,50*H))
    test('offset clock excludes exact equality',not eligible(6*H,55*H) and eligible(6*H,56*H))
    for key,y in [('full',2025),('restart',2026)]:
        start = int(datetime(y,8,1,tzinfo=UTC).timestamp())
        end = int(datetime(2026,12,1,tzinfo=UTC).timestamp())
        ds = range(start,end,6*H)
        ok = [d for d in ds if eligible(d,end)]
        test(key+' last eight reviews too late',
             ok == list(ds[:-8]) and len(ok) == timing[key]['horizon_permits'])

    watched = Watch({t:Watch(bar) for t,bar in tape().items()})
    state,normal = evaluate(watched)
    test('fixed 48 hours after entry',state == 'ok' and normal['reason'] == 'time'
         and normal['entry'] == iso(H) and normal['exit'] == iso(49*H))
    test('prior close, no D observation and opening only on expiry',
         watched.reads == {-H,*range(H,50*H,H)} and watched[-H].reads == {'close'}
         and watched[49*H].reads == {'open'})
    test('all 48 lows and surviving marks checked',
         all({'low','close'} <= watched[t*H].reads for t in range(1,49)))
    alternate = tape()
    alternate[0] = dict(open=D('.9'),low=D('.001'),close=D('.05'))
    alternate[49*H].update(low=D('.001'),close=D('.001'))
    alternate[50*H] = {}
    test('D and future changes, expiry low ignored',evaluate(alternate) == (state,normal))
    test('close refusal before entry',evaluate(Watch({-H:{'close':D(1)}})) == ('close',None))
    test('entry refusal before lows',evaluate(Watch({-H:{'close':D('.5')},H:{'open':D(1)}}))
         == ('open',None))
    missing = [(-1,'close'),(1,'open'),(49,'open')]
    missing.extend((h,field) for h in range(1,49) for field in ('low','close'))
    for t,field in missing:
        broken = tape()
        del broken[t*H][field]
        try:
            evaluate(broken)
        except p['Unpriced'] as exc:
            assert bool(exc.debit) == (field == 'low' or t>0 and field == 'close' or t == 49)
        else:
            raise AssertionError((t,field))
    test('all required fields withheld on absence',len(missing) == 99)

    repeated = {t*H:S for t in range(0,108,6)}
    orders = {**tape(),**tape(54)}
    sold,states,lookups = account(0,108,repeated,orders)
    earlier,log,access = account(0,103,repeated,tape())
    test('second expiry exactly at end refused only after first exit',
         len(earlier) == 1 and access == [iso(0)] and log[8:10] == ['busy','late'])
    second,log,access = account(0,104,repeated,orders)
    test('one extra hour admits new review without changing first sale',
         len(second) == 2 and second[0] == earlier[0] and log[8:10] == ['busy','bought'])
    test('daily and final repeats never renew',
         states == (['bought']+['busy']*8)*2 and lookups == [iso(0),iso(54*H)])
    test('second purchase on fresh review only',
         [(s['entry'],s['exit']) for s in sold] == [(iso(H),iso(49*H)),(iso(55*H),iso(103*H))])
    for h in (24,48):
        changed = repeated.copy()
        changed[h*H] = ''
        changed[(54+h)*H] = 'ETH'
        other,log,access = account(0,108,changed,orders)
        assert other == sold and access == lookups and log[h//6] == 'blank'
        assert log[(54+h)//6] == 'busy'
    test('blank before occupied and occupied before late',log[8] == 'blank' and log[-1] == 'busy')
    skipped = repeated.copy()
    skipped[54*H] = ''
    single,log,access = account(0,108,skipped,tape())
    test('no carryover after blank at first free review',
         len(single) == 1 and access == [iso(0)] and log[9:11] == ['blank','late'])
    later = {h*H:S for h in range(0,114,6)}
    later[54*H] = ''
    separate,log,access = account(0,114,later,{**tape(),**tape(60)})
    test('only subsequent new nomination can reopen',
         access == [iso(0),iso(60*H)] and separate[-1]['entry'] == iso(61*H))
    # The hour-25 open is neither an exit nor a renewal condition. Its close,
    # like any surviving mark, is required regardless of a later valid opening.
    midway = tape()
    del midway[25*H]['open']
    test('no day-one exit or renewal lookup',evaluate(midway) == ('ok',normal))
    midway[25*H]['close'] = D('NaN')
    q = p['Prices']({('kucoin',S):midway},{S:RULE})
    row,done,review,issue = p['account'](0,108*H,('full','kucoin',0),repeated,(D(8),D(8)),q)
    test('invalid day-two mark blocks subsequent reviews and retains outstanding debit',
         bool(issue) and issue['debit'] == normal['debit'] and not done and row['cash'] == ''
         and [r['status'] for r in review] == ['unresolved'])
    stopped = 0
    for t in range(1,49):
        fresh = (t//6+1)*6
        end = fresh+50
        sequence = {k*H:S for k in range(0,end,6)}
        first = tape(stop=t)
        truncated = {**first,t*H:Watch({k:v for k,v in first[t*H].items() if k!='close'})}
        state,exit_row = evaluate(Watch(truncated))
        assert state == 'ok' and exit_row['reason'] == 'stop' and exit_row['exit'] == iso(t*H)
        # If a sale precedes a review by one hour, its close can be the next prior.
        book = {**tape(fresh),**first}
        trades,log,access = account(0,end,sequence,book)
        assert access == [iso(0),iso(fresh*H)] and len(trades) == 2
        assert trades[0]['exit'] == iso(t*H) and trades[1]['entry'] == iso((fresh+1)*H)
        assert log[1:fresh//6] == ['busy']*(fresh//6-1)
        stopped += 1
    test('sale hour occupied for all 48 stop placements',stopped == 48)
    test('stopped bars never require their close or a later hour',
         truncated[48*H].reads == {'open','low'})
    for end in (49,50):
        seq = {h*H:S for h in range(0,end,6)}
        trades,log,access = account(0,end,seq,tape(stop=1))
        if end == 49:
            test('hindsight early stop cannot salvage truncated hold',
                 not trades and not access and set(log) == {'late'})
        else:
            test('one extra hour permits full term',len(trades) == 1 and access == [iso(0)])
    _,log,access = account(6,60,repeated,tape(6))
    test('restart independent of pre-start holding',log[0] == 'bought' and access == [iso(6*H)])
    grid = p['coverage']({'kucoin':{0:S,6*H:S,12*H:'',18*H:'ETH'},
                          'binance':{0:'',6*H:S}},67*H)
    test('coverage includes occupied appointments and excludes exact boundary',
         grid == {('kucoin',S):set(tape())|set(tape(6)), ('binance',S):set(tape(6))})
    verify('round61/retest/primary.py',PRIMARY)
    return dict(plan_sha256=PLAN,primary_sha256=PRIMARY,clock_sha256=CLOCK,
                nomination_sha256=GATE,synthetic=True,timing=timing,checks=checks,
                count=len(checks),stop_placements=stopped,required_field_deletions=len(missing))


if __name__ == '__main__':
    print(json.dumps(main(),indent=2))
