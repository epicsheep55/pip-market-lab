"""PIP-409. Frozen nomination code, synthetic streams and calendar metadata only."""
from datetime import UTC, datetime
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import csv
import json
import runpy
import sys

assert __debug__ and sys.version_info[:2] == (3, 12)
assert sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
IDEAS = Path(__file__).resolve().parents[2]
PINS = {
    'round55/Plan.md':'9c33f3bc9fef619382e87f357d2680b1bb15c9903b21d95e933fe5a1fd14ab52',
    'round55/breadth/gate.py':'9e0ae2db04eadf72e8b8108e452761b06319d91088249101cb7ecb32fc3a19f0',
    'round55/breadth/prepare.py':'10fb92b64b6e3fda41501965986436427e4aa1301841775660a12322a806d606',
    'round47/breadth/Freeze.json':'fbdbc690ccfbcd6d5513b4cad06be6da94c28119fa94fedb94e1f8900c5eb3cf',
    'round41/breadth/prepare.py':'eb9aac4653d1110885053bb2a294966b5067302757f4e87eadf06cf134d0d857',
    'round37/breadth/prepare.py':'3b515a30dca7f228a1d19731e4e1dea599b077278b920a669d2421f92ceaf58e',
    'round47/dip/Timing.json':'e6ee0d1d7c04074484c2348dfedc22923dbe0011ecd23c6fb6e7efedd604d9e0',
}
for name, expected in PINS.items():
    path = IDEAS/name
    assert path.resolve() == path and path.is_relative_to(IDEAS)
    assert sha256(path.read_bytes()).hexdigest() == expected, name
gate = runpy.run_path(str(IDEAS/'round55/breadth/gate.py'))
builder = runpy.run_path(str(IDEAS/'round55/breadth/prepare.py'))
calendar = runpy.run_path(str(IDEAS/'round37/breadth/prepare.py'))
reader = runpy.run_path(str(IDEAS/'round41/breadth/prepare.py'))
prior = json.loads((IDEAS/'round47/breadth/Freeze.json').read_bytes())
assert builder['PLAN'] == PINS['round55/Plan.md']
assert builder['PREVIOUS'] == PINS['round47/breadth/Freeze.json']
assert prior['reader'] == PINS['round41/breadth/prepare.py']
assert prior['helpers'] == reader['COMMON']
assert next(iter(reader['COMMON'].items())) == (
    'progress50/ideas/round37/breadth/prepare.py', PINS['round37/breadth/prepare.py'])
names = ('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
ends = (-25,-21,-17,-13,-9,-5,-1)
assert gate['SYMS'] == names
evaluate = gate['evaluate']
windows = calendar['windows']
dates, labels, H = (calendar[k] for k in ('DATES','HOURS','H'))


def synthetic(symbol, bits):
    # All peers double together once. Only the chosen symbol can gain extra steps.
    panel = {}
    for s in names:
        path = [D(1)]*168
        v = D(1)
        for i,bit in enumerate(bits):
            if i == 0:
                v *= 2
            if s == symbol and bit == '1':
                v *= 2
            path[ends[i+1]] = v
        panel[s] = path
    return panel


def positions():
    counter = 0
    for s in names:
        for mask in range(64):
            bits = f'{mask:06b}'
            x = synthetic(s,bits)
            result = evaluate(x)
            n = bits.count('1')
            assert result[s] == bits and result['rising'] == 7
            assert all(result[k] == '000000' for k in names if k != s)
            assert (result['maximum'], result['ties'], result['winner']) == (
                n, 1 if n else 7, s if n else '')
            counter += 1
    panel = synthetic('ETH','001011')
    result = evaluate(panel)
    # All unused closes must be valid, but no individual value can alter a bit.
    varied = 0
    for s in names:
        for h in range(-168,0):
            if h in ends:
                continue
            panel[s][h] = D('1e20')
            assert evaluate(panel) == result, (s,h)
            panel[s][h] = D(1)
            varied += 1
    # Touching an individual endpoint changes exactly one adjacent strict win.
    for h in ends:
        neutral = {s:[D(100)]*168 for s in names}
        neutral['SOL'][h] = D(99 if h == -25 else 101)
        tag = evaluate(neutral)
        index = max(0,ends.index(h)-1)
        assert tag['SOL'] == '0'*index+'1'+'0'*(5-index)
        assert tag['rising'] == int(h in (-25,-1)) and tag['winner'] == ''
    return dict(patterns=counter, individual_nonendpoint_changes=varied, endpoints=ends)


def rejection():
    refused = []
    def reject(label,call):
        try:
            call()
        except ValueError:
            refused.append(label)
        else:
            raise AssertionError(label)
    base = synthetic('ZEC','100001')
    for s in names:
        for h in range(-168,0):
            v = base[s][h]
            base[s][h] = D(0)
            reject((s,h), lambda:evaluate(base))
            base[s][h] = v
    zero_count = len(refused)
    refused.clear()
    for label,v in [('negative',D(-1)),('infinite',D('Infinity')),('NaN',D('NaN')),
                    ('wrong type',100),('missing value',None)]:
        reject(label,lambda:evaluate(dict(base,TAO=[v]+base['TAO'][1:])))
    reject('absent symbol',lambda:evaluate({s:base[s] for s in names[:-1]}))
    reject('extra symbol',lambda:evaluate(dict(base,extra=base['SOL'])))
    reject('167 labels',lambda:evaluate(dict(base,SOL=base['SOL'][:-1])))
    reject('169 labels',lambda:evaluate(dict(base,ETH=base['ETH']+[D(10)])))
    reject('insufficient prestart',lambda:windows(base,167))
    reject('missing final close',lambda:windows(base,169))
    records = [('BTC',j,(None,None,None,D(j+1))) for j in range(168)]
    for label,bad in [('hole',records[:7]+records[8:]),('duplicate',records[:7]+records[6:]),
                      ('permuted',records[1:]+records[:1]),('trailing',records+records[-1:])]:
        reject(label,lambda:calendar['consume'](bad,('BTC',),range(168)))
    poison = {s:[None]+seq+[None,D('NaN'),D('Infinity')] for s,seq in base.items()}
    assert evaluate(windows(poison,169)) == evaluate(base)
    return dict(zero_cells_rejected=zero_count, additional_rejections=refused,
                excluded_before_and_after=True)


def timing():
    data = json.loads((IDEAS/'round47/dip/Timing.json').read_bytes())['timing']
    assert H == 3600
    end = int(datetime(2026,12,1,tzinfo=UTC).timestamp())
    assert end == calendar['U'] and labels == range(dates[0]-168*H,dates[-1],H)
    def iso(t):
        return datetime.fromtimestamp(t,UTC).isoformat()
    for key,y in (('full',2025),('restart',2026)):
        start = int(datetime(y,8,1,tzinfo=UTC).timestamp())
        reviews = range(start,end,6*H)
        assert dates[-len(reviews):] == reviews
        allowed = [d for d in reviews if d+25*H < end]
        assert allowed == list(reviews[:-4])
        last = allowed[-1]
        assert data[key] == dict(reviews=len(reviews), horizon_permits=len(allowed),
            first_history_label=iso(start-168*H), first_comparison_from=iso(start-25*H),
            last_completed_label=iso(start-H), first_possible_entry=iso(start+H),
            last_review_with_room=iso(last), last_possible_entry=iso(last+H),
            last_possible_expiry=iso(last+25*H))
        data[key]['first_endpoints'] = [iso(start+h*H) for h in ends]
    # Opening labels certify modeled completion, not receipt. One second breaks D.
    arrivals = [(h+1)*H for h in range(-168,0)]
    assert max(arrivals) == 0 < max(arrivals[:-1]+[1]) < H
    return data


def pipeline():
    # Only one synthetic series per feed has a sawtooth every 12 hours.
    # A rising tooth beats six peers. The two resets never do.
    feeds, targets = ('kucoin','binance'), ('ETH','TAO')
    series = {}
    inspected = []
    def invented(f):
        series.clear()
        for j,s in enumerate(names):
            values = []
            for k,t in enumerate(labels):
                extra = 100000*((k+6*f)%12) if s == targets[f] else 0
                val = D((2000000*(f+1)+extra+k)*10**j)
                values.append(val)
                yield s,t,(None,None,None,val)
            series[s] = tuple(values)
    def inspect(panel):
        f,i = divmod(len(inspected),len(dates))
        assert set(panel) == set(names)
        for s in names:
            assert panel[s] == series[s][6*i:6*i+168], (f,i,s)
        inspected.append((f,i))
        return evaluate(panel)
    output,report = builder['build']({**gate,'evaluate':inspect},calendar,
        {'binance':lambda syms,hours,pins:invented(1)},
        {'SYMS':names,'kucoin':lambda idx:invented(0)}, {})
    assert report['missing'] == report['duplicates'] == 0
    assert report['hours_per_symbol'] == len(labels)
    assert len(inspected) == 3896
    choices = csv.DictReader(output['Choices.csv'].decode('ascii').splitlines())
    for d,row in zip(dates,choices,strict=True):
        assert row == dict(decision=calendar['stamp'](d),kucoin=targets[0],binance=targets[1])
    ranks = csv.DictReader(output['Ranks.csv'].decode('ascii').splitlines())
    sequences = set()
    for (f,i),row in zip(inspected,ranks,strict=True):
        winner = targets[f]
        indices = [6*i+168+h for h in ends]
        bits = ''.join('1' if (k+6*f)%12 < 8 else '0' for k in indices[:-1])
        sequences.add(bits)
        expected = {s:bits if s == winner else '000000' for s in names}
        assert row == dict(feed=feeds[f],decision=calendar['stamp'](dates[i]),rising='7',
                           **expected,maximum='4',ties='1',winner=winner)
    assert len(sequences) == 2 and any(s.startswith('0') for s in sequences)
    return dict(invented_feed_reviews=len(inspected), inspected_cells=len(inspected)*168*7,
                per_feed_unique_labels=len(labels), schedule_rows=len(dates),
                serialized_patterns=sorted(sequences), first=report['first'], last=report['last'])


def main():
    return dict(pins=PINS, timing=timing(), synthetic=positions(),
                invalid=rejection(), pipeline=pipeline())


if __name__ == '__main__':
    print(json.dumps(main(),indent=2))
