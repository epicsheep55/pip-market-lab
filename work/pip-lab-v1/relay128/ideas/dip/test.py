"""PIP-440. Synthetic challenge of decision time, locked horizon and settlement order."""
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

assert __debug__ and sys.version_info[:2] == (3,12)
assert sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode
LAB = Path(__file__).resolve().parents[3]
PLAN = '2f119085be8247023607919b927adcd4301deb439901a97d8360056c38d910a6'
PRIMARY = '6558f6aaa125f8687b1e0f1004196800539ec3b18b3649280e2887bae44a95b8'
CLOCK = '3b515a30dca7f228a1d19731e4e1dea599b077278b920a669d2421f92ceaf58e'
GATE = '07b458375ed1eb5749756bc5505aa48716ac67ca3d1c7dd2ada403673bed91bb'
H = 3600
S = 'BTC'
RULE = dict(minimum='1', maximum='100', step='1', tick='.0001',
            quote_min='.10', quote_max='100', min_funds='.10', quote_step='.001')


def verify(rel,digest):
    f = LAB/rel
    assert f == f.resolve() and f.is_relative_to(LAB) and sha256(f.read_bytes()).hexdigest() == digest, rel
    return f


def stamp(t):
    return datetime.fromtimestamp(t,UTC).strftime('%Y-%m-%dT%H:%MZ')


def rejects(fn):
    try:
        fn()
    except (ValueError, AssertionError):
        return True
    return False


def decisions(p,clock,old):
    names = old['SYMS']
    duration = p['duration']
    assert all(duration('',n) == 0 for n in range(8))
    for n in (-1,0,3,8,7.0,'7',None,True):
        assert rejects(lambda:duration(S,n))
    count = 0
    for candidate in names:
        peers = [s for s in names if s != candidate]
        for n in (4,5,6,7):
            # Exactly four peers decline on the last transition. Only the
            # candidate rises on that transition. The day can still be unanimous.
            book = {s:[D(1)]*168 for s in names}
            book[candidate][-1] = D('1.1')
            for j,s in enumerate(peers):
                book[s][-1] = D('1.1') if j < n-1 else D(1)
                book[s][-2] = D('1.2') if j < 4 else book[s][-1]
            original = old['evaluate'](book)
            assert (original['winner'],original['rising']) == (candidate,n)
            hold = duration(original['winner'],original['rising'])
            assert hold == (72 if n == 7 else 24)
            for tail in ([],[None,D('NaN')],[D('1e10'),D('1e-10')]):
                wide = {s:[None]+v+tail for s,v in book.items()}
                result = old['evaluate'](clock['windows'](wide,169))
                assert result == original and duration(result['winner'],result['rising']) == hold
            count += 1
        # The seventh coin goes flat by changing the earlier endpoint only.
        book[peers[-1]][-25] = book[peers[-1]][-1]
        flat = old['evaluate'](book)
        assert flat['winner'] == candidate and flat['rising'] == 6
        assert duration(flat['winner'],flat['rising']) == 24
        book[peers[-1]][-25] = D(1)
        book[peers[-1]][-1] = D(1)
        flat = old['evaluate'](book)
        assert flat['winner'] == candidate and duration(flat['winner'],flat['rising']) == 24
    # Warmup is mandatory before a horizon can be assigned.
    for h in (-168,-25,-1):
        bad = {s:seq.copy() for s,seq in book.items()}
        bad[S][h] = D(0)
        assert rejects(lambda:old['evaluate'](bad))
    assert rejects(lambda:clock['windows'](book,167))
    return dict(original_candidates=count, future_variants=count*3,
                flat_endpoint_changes=len(names)*2, invalid_history_cases=4)


def timing(p,clock):
    dates = clock['DATES']
    for i,d in enumerate(dates):
        assert clock['windows']({S:clock['HOURS']},168+6*i)[S] == range(d-168*H,d,H)
    result = {}
    end = int(datetime(2026,12,1,tzinfo=UTC).timestamp())
    for key,year,n in [('full',2025,1948),('restart',2026,488)]:
        start = int(datetime(year,8,1,tzinfo=UTC).timestamp())
        reviews = range(start,end,6*H)
        assert dates[-n:] == reviews and len(reviews) == n
        row = dict(reviews=n,first_prior=stamp(start-168*H),first_day_from=stamp(start-25*H),
                   last_prior=stamp(start-H),first_entry=stamp(start+H))
        for hold in (24,72):
            permitted = [d for d in reviews if p['eligible'](d,end,hold)]
            assert permitted == list(reviews[:-(hold//6)])
            d = permitted[-1]
            row[str(hold)] = dict(if_every_review_used_this_hold=len(permitted),
                last_review=stamp(d),last_entry=stamp(d+H),last_sale=stamp(d+(hold+1)*H))
        result[key] = row
    return result


class Watch(dict):
    def __init__(self,data):
        super().__init__(data)
        self.seen = set()
    def __getitem__(self,key):
        assert key in self, ('forbidden time or field',key)
        self.seen.add(key)
        return super().__getitem__(key)
    def get(self,key,*a):
        return self[key]


def tape(hold,d=0,stop=None):
    out = {(d-1)*H:{'close':D('.5')}}
    for h in range(1,hold+1):
        out[(d+h)*H] = dict(open=D('.50'),low=D('.48'),close=D('.49'))
        if h == stop:
            out[(d+h)*H]['low'] = D('.40')
            return out
    out[(d+hold+1)*H] = {'open':D('.50')}
    return out


def ledger(p,start,end,picks,book,fee=0):
    original = picks.copy()
    prices = p['Prices']({('kucoin',S):book},{S:RULE})
    _,trades,rows,issue = p['account'](start*H,end*H,('restart' if start else 'full','kucoin',fee),
                                     picks,(D(8),D(8)),prices)
    assert not issue and picks == original
    return trades,[r['status'] for r in rows],[r['decision'] for r in prices.log]


def schedule(end,hold,other):
    return {t*H:(S,other if t else hold) for t in range(0,end,6)}


def branch(p,hold):
    other = 96-hold
    expiry = hold+1
    fresh = hold+6
    checks = []
    def test(label,truth):
        assert truth,(label,hold)
        checks.append(label)
    def run(book):
        return p['evaluate'](0,D('.62'),RULE,book,0,hold)
    for shift in (0,12):
        test(f'strict end with offset {shift}',not p['eligible'](shift*H,(shift+expiry)*H,hold)
             and p['eligible'](shift*H,(shift+expiry+1)*H,hold))
    watched = Watch({t:Watch(bar) for t,bar in tape(hold).items()})
    status,sale = run(watched)
    test('entry at D+1 and precommitted expiry',status == 'ok' and sale['entry'] == stamp(H)
         and sale['exit'] == stamp(expiry*H) and sale['reason'] == 'time')
    test('D excluded and expiry opening only',
         watched.seen == {-H,*range(H,(expiry+1)*H,H)}
         and watched[-H].seen == {'close'} and watched[expiry*H].seen == {'open'})
    test('all lows and surviving closes',all({'low','close'} <= watched[t*H].seen
                                               for t in range(1,expiry)))
    altered = tape(hold)
    altered[0] = {'open':D(100)}
    altered[expiry*H].update(low=D('.01'),close=D('.01'))
    altered[(expiry+1)*H] = {}
    test('no expiry low or future leakage',run(altered) == (status,sale))
    test('close refusal before opening',run(Watch({-H:{'close':D(1)}})) == ('close',None))
    test('opening refusal before any lows',
         run(Watch({-H:{'close':D('.5')},H:{'open':D(1)}})) == ('open',None))
    missing = [(-1,'close'),(1,'open'),(expiry,'open')]
    missing.extend((t,f) for t in range(1,expiry) for f in ('low','close'))
    for t,f in missing:
        bad = tape(hold)
        del bad[t*H][f]
        try:
            run(bad)
        except p['Unpriced'] as err:
            assert bool(err.debit) == (t > 1 or t == 1 and f != 'open')
        else:
            raise AssertionError((hold,t,f))
    test('missing required fields withheld',len(missing) == 2*hold+3)
    seq = schedule(expiry,hold,hold)
    trades,states,lookups = ledger(p,0,expiry,seq,tape(hold,stop=1))
    test('no shorter substitution even if an early stop fits',not trades and not lookups
         and set(states) == {'late'})
    end = fresh+other+6
    seq = schedule(end,hold,other)
    book = {**tape(hold),**tape(other,fresh)}
    for fee in (0,200):
        trades,states,lookups = ledger(p,0,end,seq,book,fee)
        test(f'busy votes cannot revise or renew under fee {fee}',
             states == ['bought']+['busy']*(hold//6)+['bought']+['busy']*(other//6)
             and lookups == [stamp(0),stamp(fresh*H)]
             and [r['exit'] for r in trades] == [stamp(expiry*H),stamp((fresh+other+1)*H)])
        reset,_,access = ledger(p,fresh,end,seq,book,fee)
        test(f'restart retains next branch under fee {fee}',access == [stamp(fresh*H)]
             and reset[0]['entry'] == stamp((fresh+1)*H) and reset[0]['exit'] == trades[-1]['exit'])
    changed = seq.copy()
    changed[hold*H] = ('',0)
    changed[fresh*H] = ('',0)
    trades,states,access = ledger(p,0,end,changed,tape(hold))
    test('blank beats busy and cannot carry an earlier nomination forward',len(trades) == 1
         and access == [stamp(0)] and states[hold//6:hold//6+3] == ['blank','blank','late'])
    # The same calendar can contain a pre-start position that a reset must discard.
    reset,_,access = ledger(p,6,other+12,seq,tape(other,6))
    test('restart ignores earlier occupied state',access == [stamp(6*H)] and reset[0]['entry'] == stamp(7*H)
         and reset[0]['exit'] == stamp((other+7)*H))
    for t in range(1,expiry):
        stop = tape(hold,stop=t)
        short = {**stop,t*H:Watch({k:v for k,v in stop[t*H].items() if k != 'close'})}
        state,stopped = run(Watch(short))
        assert state == 'ok' and stopped['reason'] == 'stop' and stopped['exit'] == stamp(t*H)
        assert short[t*H].seen == {'open','low'}
        next_d = 6*(t//6+1)
        # Both appointments must fit even without a stop. Suppress third orders
        # after an early stop so each case checks exactly one new admission.
        end = max(expiry+1,next_d+other+2)
        next_seq = schedule(end,hold,other)
        for k in range(next_d+6,end,6):
            next_seq[k*H] = ('',0)
        rows,log,hits = ledger(p,0,end,next_seq,{**tape(other,next_d),**stop})
        assert hits == [stamp(0),stamp(next_d*H)] and len(rows) == 2
        assert rows[1]['entry'] == stamp((next_d+1)*H)
        assert log[1:next_d//6] == ['busy']*(next_d//6-1)
    test('all stop placements block through sale hour',t == hold)
    return dict(checks=checks,stop_placements=hold,required_field_deletions=len(missing))


def mixed(p):
    # Identical decision details apart from the committed hold cannot share an exit.
    prices = p['Prices']({('kucoin',S):tape(72)},{S:RULE})
    info = dict(window='full',feed='kucoin',micro=0,decision=stamp(0),symbol=S)
    for hold in (24,72,72,24):
        status,row,_ = prices.lookup(info,0,D('.62'),hold)
        assert status == 'ok' and row['exit'] == stamp((hold+1)*H)
    assert len(prices.cache) == len(prices.new) == 2
    # A long vote with too little room is discarded. A fresh short vote still fits.
    end = 48
    picks = schedule(end,72,24)
    rows,states,access = ledger(p,0,end,picks,tape(24,6))
    assert states[:2] == ['late','bought'] and access == [stamp(6*H)]
    assert rows[0]['exit'] == stamp(31*H)
    grid = p['coverage']({'kucoin':{0:(S,72),6*H:(S,24),12*H:('',0)},
                          'binance':{0:(S,24),6*H:(S,72)}},79*H)
    assert grid == {('kucoin',S):set(tape(72))|set(tape(24,6)), ('binance',S):set(tape(24))}
    for value in [(S,0),(S,48),('',24),('',72),(S,24.0)]:
        assert rejects(lambda:p['coverage']({'kucoin':{0:value}},100*H))
    return ['separate cache per hold','late long then fresh short','coverage by decision and feed',
            'invalid appointment or hold rejected']


def main():
    verify('relay128/ideas/Plan.md',PLAN)
    path = 'relay128/ideas/retest/primary.py'
    p = runpy.run_path(str(verify(path,PRIMARY)))
    clock = runpy.run_path(str(verify('progress50/ideas/round37/breadth/prepare.py',CLOCK)))
    old = runpy.run_path(str(verify('progress50/ideas/round47/breadth/gate.py',GATE)))
    assert p['HOLDS'] == (24,72) and p['ENTRY'] == p['H'] == H
    assert p['PINS'][p['PLAN']] == PLAN
    result = dict(plan_sha256=PLAN,primary_sha256=PRIMARY,clock_sha256=CLOCK,nomination_sha256=GATE,
                  synthetic=True,decision=decisions(p,clock,old),timing=timing(p,clock),
                  branches={str(hold):branch(p,hold) for hold in (24,72)},mixed=mixed(p))
    result['count'] = len(result['mixed'])+sum(len(row['checks']) for row in result['branches'].values())
    verify(path,PRIMARY)
    return result


if __name__ == '__main__':
    print(json.dumps(main(),indent=2))
