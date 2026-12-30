"""Read only previously saved hourly SOL and BTC bars. No price outcomes here."""
from datetime import UTC, datetime
from pathlib import Path
from decimal import Decimal as D, getcontext
from hashlib import sha256
import csv, io, json, sys

assert sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
assert sys.dont_write_bytecode and __debug__
getcontext().prec = 50
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
H = 3600
def epoch(s): return int(datetime.fromisoformat(s).replace(tzinfo=UTC).timestamp())
def stamp(t): return datetime.fromtimestamp(t, UTC).strftime('%Y-%m-%dT%H:%MZ')
L, R, U = map(epoch, ('2025-08-01', '2026-08-01', '2026-12-01'))
def hashed(f): return sha256(f.read_bytes()).hexdigest()
def encoded(x): return (json.dumps(x, indent=2, sort_keys=True, default=str)+'\n').encode('ascii')
def table(rows):
    target = io.StringIO(newline='')
    out = csv.DictWriter(target, fieldnames=list(rows[0]), lineterminator='\n')
    out.writeheader()
    out.writerows(rows)
    return target.getvalue().encode('ascii')
def keep(filename, raw, create):
    p = HERE/filename
    if create:
        with p.open('xb') as f: f.write(raw)
    assert p.read_bytes() == raw, filename
    return hashed(p)

PINS = {
    'sprint50/creative/freeze/Freeze.md':'f4aac7a9c66cccf28587bd5a7790417cd569c995cd4913645e7da8cf254c2df5',
    'teams/quantity_hold/Rules.json':'92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e',
    'teams/quantity_hold/Source.json':'cbfd7b2870420b40fc079eb16d04e8252143f7e4c1f3a9230b67d4a543796f1e',
    'progress50/preflight/catalog.py':'1f6556b34ec7b20c4944c6f7dd300605c6051b66e14c7de831a135aad1eb6d81'
}
def histories():
    for name, sig in PINS.items(): assert hashed(LAB/name) == sig, name
    src = json.loads((LAB/'teams/quantity_hold/Source.json').read_bytes())
    assert not src['stopped']
    bars, pins = {}, PINS.copy()
    for symbol in ['SOL','BTC']:
        data = {}
        path = f'venue_public/{symbol}.csv'
        pins[path] = hashed(LAB/path)
        assert pins[path] == src['sha256'][symbol]
        lines = csv.reader(io.StringIO((LAB/path).read_text(encoding='ascii')),strict=True)
        assert next(lines) == 'epoch open high low close volume turnover'.split()
        for row in lines:
            t = int(row[0])
            if not L <= t < U: continue
            op,hi,lo,cl,v,a = vals = tuple(map(D,row[1:]))
            assert all(z.is_finite() and z>0 for z in vals)
            assert lo <= min(op,cl) <= max(op,cl) <= hi
            assert t == L + H*len(data), (symbol,t,'missing or duplicate hour')
            data[t] = op,hi,lo,cl
        assert len(data) == (U-L)//H
        bars[symbol] = data
    return bars, pins

def nominations(bars):
    rows = []
    for d in range(epoch('2025-08-04'), U, 168*H):
        row = dict(decision=stamp(d),status='eligible',sol0='',sol1='',btc0='',btc1='',select='')
        if d-169*H<L: row['status']='warmup'
        elif d+73*H>=U: row['status']='horizon'
        else:
            s0,s1,b0,b1 = [bars[s][d-i*H][3] for s in ['SOL','BTC'] for i in [169,1]]
            row.update(sol0=s0,sol1=s1,btc0=b0,btc1=b1,select=int(s1<s0 and s1*b0>b1*s0))
        rows.append(row)
    assert rows[1]['decision']=='2025-08-11T00:00Z' and rows[-1]['status']=='horizon'
    return rows

def check_catalog(rows):
    # Project the shorter window on the full index only for exact signatures.
    # Compare dated pairs separately on the shared calendar, with no padding.
    sys.path.insert(0,str(LAB/'progress50/preflight'))
    import catalog as c
    assert c.HERE == LAB/'progress50/preflight'
    db = c.build('later')
    dates = c.TIMES['later']
    n = (U-L)//(6*H)
    assert list(dates[:n]) == [stamp(t) for t in range(L,U,6*H)]
    results = {}
    for rule in ['candidate','monday']:
        chosen = {(dates.index(r['decision']),'SOL') for r in rows
                  if r['status']=='eligible' and (rule=='monday' or r['select'])}
        assert chosen
        sig = c.signature(chosen,'later')
        assert all(i['fingerprint']!=sig for i in db['registry'].values())
        checks = []
        for name,prior in db['picks'].items():
            old = {(i,s) for i,s in prior if i<n}
            common = len(old & chosen)
            union = len(old | chosen)
            assert common*100 < union*95, name
            checks.append(dict(prior=name, common=common, union=union))
        results[rule] = dict(nonblank=len(chosen),prefix_slots=n,full_slots=len(dates),
            padded_hash=sig,exact_padded_matches=0,total_index=len(db['registry']),
            clipped_comparisons=len(checks),opaque=len(db['registry'])-len(checks),
            closest=max(checks,key=lambda x:x['common']/x['union']))
    assert results['candidate']['nonblank'] < results['monday']['nonblank']
    return results

def prepare(save=False):
    bars,pins = histories()
    rows = nominations(bars)
    comparisons = check_catalog(rows)
    proof = dict(inputs=pins,code=hashed(HERE/'prepare.py'),first=stamp(L),exclusive_end=stamp(U),
                 hourly_rows_per_asset=len(bars['SOL']),missing=0,calendar=keep('Decisions.csv',table(rows),save),
                 checked_schedules=comparisons)
    pin=keep('Preflight.json',encoded(proof),save)
    return bars,rows,pin,comparisons

if __name__=='__main__':
    assert sys.argv[1:] in (['seal'],['verify'])
    print(prepare(sys.argv[1]=='seal')[2:])
