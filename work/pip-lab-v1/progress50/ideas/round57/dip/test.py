"""PIP-419. Isolated synthetic endpoint and chronology checks. No market records."""
import csv
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

assert __debug__ and sys.version_info[:2] == (3,12)
assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
IDEAS = Path(__file__).resolve().parents[2]
BUILDER = 'round57/breadth/prepare.py'
BUILD_PIN = '3b4898b952ed1fddb3e34d90c28eefb99d4ba4984827be9d9248eb342847144e'
PINS = {
    'round57/Plan.md':'f1b1d1b0a0bf31f74887114e7807ca9e5044bdbd1d9ae9033a337da798464139',
    'round57/breadth/gate.py':'d87378f5f81d660fcb1c5a759d56b4c41d621c622f63aee5425d5329a7de1496',
    'round55/dip/Timing.json':'63e9b2fbb89986c7f667e6ab707195e7ca5de99e0e86e051a413802134bbf3be',
    'round47/breadth/gate.py':'07b458375ed1eb5749756bc5505aa48716ac67ca3d1c7dd2ada403673bed91bb',
    'round47/breadth/Freeze.json':'fbdbc690ccfbcd6d5513b4cad06be6da94c28119fa94fedb94e1f8900c5eb3cf',
    'round41/breadth/prepare.py':'eb9aac4653d1110885053bb2a294966b5067302757f4e87eadf06cf134d0d857',
    'round37/breadth/prepare.py':'3b515a30dca7f228a1d19731e4e1dea599b077278b920a669d2421f92ceaf58e',
}
for rel,expected in PINS.items():
    path = IDEAS/rel
    assert path == path.resolve() and path.is_relative_to(IDEAS)
    assert sha256(path.read_bytes()).hexdigest() == expected, rel
gate = runpy.run_path(str(IDEAS/'round57/breadth/gate.py'))
prior = runpy.run_path(str(IDEAS/'round47/breadth/gate.py'))
calendar = runpy.run_path(str(IDEAS/'round37/breadth/prepare.py'))
stream = runpy.run_path(str(IDEAS/'round41/breadth/prepare.py'))
frozen = json.loads((IDEAS/'round47/breadth/Freeze.json').read_bytes())
assert frozen['reader'] == PINS['round41/breadth/prepare.py']
assert frozen['programs']['gate.py'] == PINS['round47/breadth/gate.py']
assert frozen['helpers'] == stream['COMMON']
assert next(iter(stream['COMMON'].items())) == (
    'progress50/ideas/round37/breadth/prepare.py', PINS['round37/breadth/prepare.py'])
names = tuple('BNB BTC ETH SOL TAO XRP ZEC'.split())
assert names == prior['SYMS'] == gate['SYMS']
rules = {s:dict(minimum=D('.001'), maximum=D('1000'), step=D('.001'), tick=D('.000001'),
                quote_min=D('.1'), quote_max=D(1000), min_funds=D('.1')) for s in names}
evaluate = gate['evaluate']
dates,labels,H,stamp,windows = (calendar[k] for k in ('DATES','HOURS','H','stamp','windows'))


def history(symbol,h):
    # One weak hour, the same five daily risers and identical close endpoints.
    panel = {s:[D(1)]*168 for s in names}
    peers = [s for s in names if s != symbol][:4]
    for t in range(-24,0):
        if t >= h:
            panel[symbol][t] = D('1.02')
        v = '.99' if t == h == -24 else '1.03' if t < h else '1.01'
        for peer in peers:
            panel[peer][t] = D(v)
    return panel


def chronology():
    results = []
    for s in names:
        anchor = evaluate(history(s,-1),s,rules)
        for h in range(-24,0):
            book = history(s,h)
            vote = prior['evaluate'](book)
            assert (vote['rising'],vote['down_hours'],vote['winner']) == (5,1,s)
            assert evaluate(book,s,rules) == anchor
            results.append((s,h))
    sample = history('ETH',-12)
    anchor = evaluate(sample,'ETH',rules)
    changes = 0
    # Hold the original nomination fixed while changing any other positive close.
    for s in names:
        for h in range(-168,0):
            if s == 'ETH' and h in (-25,-1):
                continue
            value = sample[s][h]
            sample[s][h] = D('1e-10')
            assert evaluate(sample,'ETH',rules) == anchor, (s,h)
            sample[s][h] = value
            changes += 1
    for h in (-25,-1):
        changed = history('ETH',-12)
        changed['ETH'][h] = D('1.012345')
        rank,checks = evaluate(changed,'ETH',rules)
        assert rank['candidate'] == 'ETH' and len(checks) == 2
        assert all((r['prior'],r['latest']) == (changed['ETH'][-25],changed['ETH'][-1])
                   for r in checks)
    for tail in ([None,D('NaN')],[D('1e-10'),D('1e20')],[]):
        outer = {s:[None]+seq+tail for s,seq in sample.items()}
        panel = windows(outer,169)
        assert prior['evaluate'](panel)['winner'] == 'ETH'
        assert evaluate(panel,'ETH',rules) == anchor
    return dict(original_placements=len(results), fixed_candidate_mutations=changes,
                endpoint_mutations=2, excluded_past_and_future_cases=3)


def invalid():
    sample = history('SOL',-1)
    rejected = []
    def refuse(label,fn):
        try:
            fn()
        except ValueError:
            rejected.append(label)
        else:
            raise AssertionError(label)
    for s in names:
        for h in range(-168,0):
            saved = sample[s][h]
            sample[s][h] = D(0)
            refuse((s,h),lambda:evaluate(sample,'SOL',rules))
            sample[s][h] = saved
    total = len(rejected)
    rejected.clear()
    for h in (-168,-25,-1):
        for name,value in [('negative',D(-1)),('NaN',D('NaN')),('infinite',D('Infinity')),
                           ('missing',None),('wrong type',1)]:
            bad = history('SOL',-1)
            bad['SOL'][h] = value
            refuse(f'{name} at {h}',lambda:evaluate(bad,'SOL',rules))
    refuse('blank still needs warmup',lambda:evaluate(bad,'',rules))
    refuse('absent asset',lambda:evaluate({s:sample[s] for s in names[:-1]},'SOL',rules))
    refuse('short',lambda:evaluate(dict(sample,SOL=sample['SOL'][:-1]),'SOL',rules))
    refuse('long',lambda:evaluate(dict(sample,SOL=sample['SOL']+[D(1)]),'SOL',rules))
    refuse('warmup underflow',lambda:windows(sample,167))
    refuse('incomplete last hour',lambda:windows(sample,169))
    bars = [('ETH',k,(None,None,None,D(k+1))) for k in range(168)]
    for label,bad in [('missing label',bars[:-1]),('duplicate',bars[:8]+bars[7:]),
                      ('permuted',bars[1:]+bars[:1]),('trailing',bars+bars[:1])]:
        refuse(label,lambda:calendar['consume'](bad,('ETH',),range(168)))
    return dict(zero_rejections=total, other_rejections=rejected)


def timing():
    records = json.loads((IDEAS/'round55/dip/Timing.json').read_bytes())['timing']
    assert H == 3600
    end = int(datetime(2026,12,1,tzinfo=UTC).timestamp())
    assert end == calendar['U'] and labels == range(dates[0]-168*H,dates[-1],H)
    def iso(t):
        return datetime.fromtimestamp(t,UTC).isoformat()
    for key,year in (('full',2025),('restart',2026)):
        start = int(datetime(year,8,1,tzinfo=UTC).timestamp())
        reviews = range(start,end,6*H)
        assert dates[-len(reviews):] == reviews
        allowed = [d for d in reviews if d+25*H < end]
        assert allowed == list(reviews[:-4])
        last = allowed[-1]
        rec = records[key]
        del rec['first_endpoints']
        assert rec == dict(reviews=len(reviews), horizon_permits=len(allowed),
            first_history_label=iso(start-168*H),first_comparison_from=iso(start-25*H),
            last_completed_label=iso(start-H),first_possible_entry=iso(start+H),
            last_review_with_room=iso(last),last_possible_entry=iso(last+H),
            last_possible_expiry=iso(last+25*H))
        assert windows({'BTC':labels},(start-labels.start)//H)['BTC'] == range(start-168*H,start,H)
        receipt = {t:t+H for t in range(start-168*H,start,H)}
        assert receipt[start-H]-receipt[start-25*H] == 24*H
        assert max(receipt.values()) == start
        receipt[start-H] += 1
        assert start < max(receipt.values()) < start+H
    return records


def pipeline():
    prep = IDEAS/BUILDER
    assert prep.resolve() == prep and sha256(prep.read_bytes()).hexdigest() == BUILD_PIN
    prepare = runpy.run_path(str(prep))
    assert prepare['PLAN'] == PINS['round57/Plan.md']
    assert prepare['PREVIOUS'] == PINS['round47/breadth/Freeze.json']
    # Give every (feed, symbol, opening hour) a distinct tag. No valid OHLC field
    # other than close exists. The fixed mock nominees include all final reviews.
    feeds = ('kucoin','binance')
    def tag(f,j,k):
        return D((f+1)*1000000+j*100000+k+40000*((k+12*f)%48>=24)).scaleb(-6)
    def pick(f,i):
        if i not in (0,len(dates)-488) and i < len(dates)-4 and (i+3*f)%11 == 4:
            return ''
        return names[(i+2*f)%7]
    original = {feed:{stamp(d):pick(f,i) for i,d in enumerate(dates)}
                for f,feed in enumerate(feeds)}
    series = {}
    def invented(f):
        series.clear()
        for j,s in enumerate(names):
            seq = []
            for k,t in enumerate(labels):
                v = tag(f,j,k)
                seq.append(v)
                yield s,t,(None,None,None,v)
            series[s] = tuple(seq)
    inspected = []
    expected = {}
    repeated = 0
    def inspect(panel,candidate,terms):
        nonlocal repeated
        f,i = divmod(len(inspected),len(dates))
        assert set(panel) == set(names) and candidate == pick(f,i)
        for s in names:
            assert panel[s] == series[s][6*i:6*i+168], (f,i,s)
        rank,checks = evaluate(panel,candidate,terms)
        if dates[i] >= calendar['R']:
            # Rebuild an isolated restart using only its own warmup and later history.
            rel = (dates[i]-calendar['R'])//H
            first = calendar['R']-168*H
            restart = {s:tuple(tag(f,j,(first-labels.start)//H+rel+k) for k in range(168))
                       for j,s in enumerate(names)}
            assert panel == restart and evaluate(restart,candidate,terms) == (rank,checks)
            repeated += 1
        key = feeds[f], stamp(dates[i])
        expected[key] = rank
        assert len(checks) == (2 if candidate else 0)
        inspected.append(key)
        return rank,checks
    out,report = prepare['build'](
        {'SYMS':names,'evaluate':inspect},calendar,{'binance':lambda names,hours,pins:invented(1)},
        {'SYMS':names,'kucoin':lambda index:invented(0)}, {},original,rules)
    assert len(inspected) == 3896 and repeated == 976
    assert report['missing'] == report['duplicates'] == 0
    def rows(name):
        return csv.DictReader(out[name+'.csv'].decode('ascii').splitlines())
    for d,row in zip(dates,rows('Choices'),strict=True):
        assert row == dict(decision=stamp(d),**{f:expected[f,stamp(d)]['winner'] for f in feeds})
    expected_rows = {}
    for key,row in zip(inspected,rows('Ranks'),strict=True):
        feed,decision = key
        assert row == dict(feed=feed,decision=decision,**expected[key])
        c = row['candidate']
        if c:
            for m,col in [(0,'base'),(200,'extra')]:
                expected_rows[feed,decision,c,m] = row[col]
    times = {stamp(d):d for d in dates}
    seen = set()
    late = restart = 0
    for row in rows('Guard'):
        feed,t,c,m = row['feed'],row['decision'],row['symbol'],int(row['micro'])
        key = feed,t,c,m
        assert key not in seen and expected_rows[key] == row['status']
        seen.add(key)
        d = times[t]
        f,j = feeds.index(feed),names.index(c)
        for col,h in (('prior',25),('latest',1)):
            k = labels.index(d-h*H)
            assert D(row[col]) == tag(f,j,k), (key,col)
        late += d+25*H >= calendar['U']
        restart += d >= calendar['R']
    assert seen == expected_rows.keys() and late == 16
    assert report['guard_rows'] == len(seen)
    assert report['hours_per_symbol'] == len(labels)
    for feed in feeds:
        for start,count in [('full',1948),('restart',488)]:
            stats = report['counts'][feed+'|'+start]
            assert stats['dates'] == count
            assert stats['original'] == sum(bool(original[feed][stamp(t)]) for t in dates[-count:])
    assert {bool(r['winner']) for r in expected.values()} == {True,False}
    return dict(invented_feed_reviews=len(inspected), inspected_cells=len(inspected)*7*168,
                per_feed_unique_labels=len(labels),schedule_rows=len(dates),
                nonblank_original=len(seen)//2, guard_rows=len(seen),
                independently_rebuilt_restart_reviews=repeated,
                restart_guard_rows=restart, too_late_guard_rows=late,
                first=stamp(labels[0]),last=stamp(labels[-1]))


def main(gate_only=False):
    result = dict(pins=PINS,timing=timing(),synthetic=chronology(),invalid=invalid())
    if not gate_only:
        result['pins'] = {**PINS,BUILDER:BUILD_PIN}
        result['pipeline'] = pipeline()
    return result


if __name__ == '__main__':
    assert sys.argv[1:] in ([],['--gate-only'])
    print(json.dumps(main(bool(sys.argv[1:])),indent=2))
