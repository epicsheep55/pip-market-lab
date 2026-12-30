"""PIP-377. Match previously recorded terms without application of the new renewal rule."""
import contextlib
import csv
import hashlib
import io
import json
import runpy
import sys
from collections import Counter
from datetime import datetime as dt
from decimal import Decimal as D
from pathlib import Path

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError('Python 3.12 -B -I -S required')
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
old = 'ideas/round35/'
seal = '37313d68258fd209ef537814fdf479a65a0ec4a4e10a313b32be1361ac52a623'
manifest = (ROOT/old/'Release.json').read_bytes()
assert hashlib.sha256(manifest).hexdigest()==seal
files = json.loads(manifest)['files']
for f in ('recovery/verify.py','recovery/Reuse.csv','recovery/Pins.json'):
    assert hashlib.sha256((ROOT/old/f).read_bytes()).hexdigest()==files[f]
with contextlib.redirect_stdout(io.StringIO()):
    # This pinned historical verifier only reads saved output in verification mode.
    active = sys.argv
    try:
        sys.argv = [old+'recovery/verify.py']
        ref = runpy.run_path(str(ROOT/old/'recovery/verify.py'))
    finally:
        sys.argv = active
read,load,rows,pins = (ref[n] for n in ('read','load','rows','PINS'))
counts,picks,quotes,rules = (ref[n] for n in ('counts','picks','quotes','rules'))
H,END,START = (ref[n] for n in ('H','END','START'))
read(old+'Release.json',seal)
for f in ('recovery/verify.py','recovery/Reuse.csv','recovery/Pins.json'):
    read(old+f,files[f])
read('ideas/round43/Plan.md','b8e8e543ac59a32b2f1142ba5d227cad91103e2f09e6bee2f7366457b74defee')
assert len(counts)==8 and len(quotes)==3560
assert len(quotes)==2*sum(bool(r[f]) for r in picks.values() for f in ref['FEEDS'])
assert pins['source/Agreement.json']=='a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3'
assert pins['robustness/round29/Opportunities.csv']=='058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e'
assert pins['robustness/round29/Prices.json']=='9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42'


def repeats():
    out = {}
    for t,r in picks.items():
        d = dt.fromisoformat(t)
        if d+49*H>=END:
            continue
        next_t = (d+18*H).strftime('%Y-%m-%dT%H:%MZ')
        for f in ref['FEEDS']:
            if not r[f] or picks[next_t][f]!=r[f]:
                continue
            for m in ref['FEES']:
                k = f,m,t,r[f]
                second = f,m,next_t,r[f]
                assert k in quotes and second in quotes and k not in out
                out[k] = second
    assert len(set(out.values()))==len(out)
    return out


def conventions():
    sale = read('../teams/quantity_hold/replay.py',pins['../teams/quantity_hold/replay.py']).decode()
    assert 'D(".85")' in sale and 'threshold = ticket.price*STOP' in sale
    assert sale.index('if t == planned:') < sale.index('elif not passive and bar.l <= threshold:')
    assert 'min(threshold,bar.o)' in sale
    hold = read('continuation/day.py',pins['continuation/day.py']).decode()
    assert 'limit=buy*v.STOP' in hold and 'for t in range(when,when+DAY,v.H):' in hold
    assert "if hour.l<=limit:return record(t,'stop',min(limit,hour.o))" in hold
    assert "record(when,'time',bar(series,when,'final_open',debit).o)" in hold
    assert "gross_price(hour.c,q,rule,t,'extra_mark',debit)" in hold
    independent = read('evidence/round16/calculator/extend.py',
        '699ad3891d3aa1db85682debd94c080f7be0bb9a29d0a5f514b942529b2bee22').decode()
    assert 'level = D(".85") * buy' in independent
    assert independent.index('if h == scheduled:') < independent.index('if bar.low <= level:')
    assert 'return close(h, "time", bar.opening)' in independent
    assert 'return close(h, "stop", min(bar.opening, level))' in independent


def index(pair):
    # The second nomination's eligibility never selects an archived held record.
    ready = {k for k in pair if quotes[k]['reason']=='time'}
    stock, values, gross = {}, {}, {}
    def collect(file,pin,primary):
        output = {}
        for i,r in enumerate(rows(file,pin),2):
            if r.get('period')=='early' or r.get('mode','continuation')!='continuation':
                continue
            k = r.get('execution','kucoin'),r['micro'],r['decision'],r['symbol']
            if k not in ready or int(r.get('extended',r.get('renewals')))!=1:
                continue
            assert r.get('period','later') in ('later','recent')
            cap = min(D('.62'),(D(r['settled'])-D(r['net']))/10)
            assert cap==D(r.get('cap','.62'))==D('.62')
            q = quotes[k]
            assert q['status']=='ok' and r['entry']==q['entry']
            assert all(D(r[x])==D(q[x]) for x in ('buy','units','debit'))
            d,x = dt.fromisoformat(k[2]),dt.fromisoformat(r['exit'])
            assert d+49*H < END
            assert (x==d+49*H and r['reason']=='time') or (d+25*H<=x<d+49*H and r['reason']=='stop')
            if r['reason']=='stop':
                assert D(r['sell'])<=D(r['buy'])*D('.85')*D('.999')
            ref['check_amounts'](r,rules)
            signature = (r['entry'],r['exit'],r['reason'],*(D(r[n])for n in 'units buy sell debit credit net'.split()))
            assert output.setdefault(k,signature)==signature
            if primary:
                assert values.setdefault(k,signature)==signature and gross.setdefault(k,D(r['gross']))==D(r['gross'])
                stock.setdefault(k,(file,i,r['reason']))
        return output
    for folder, prefix, order, first, second in [
            ('source/','',21,'primary','secondary'),
            ('continuation/','',16,'operator','calculator'),
            ('feasible/','',20,'first','second'),
            ('continuation/','Missing-',17,'first','second')]:
        name = folder+prefix+('Agreement.json' if not prefix else 'agreement.json')
        agreement = load(name,pins[name])
        receipt = load(folder+prefix+('Receipt.json' if not prefix else 'receipt.json'),agreement[first])
        independent = 'evidence/round'+str(order)+'/calculator/'
        proof = load(independent+('Summary.json' if order==20 else 'Receipt.json'),agreement[second])
        rule = 'evidence/round16/calculator/extend.py'
        assert (proof['code']['extend.py'] if order==16 else proof['inputs'][rule])==pins[rule]
        name = prefix+('Sales.csv' if not prefix else 'sales.csv')
        a = collect(folder+name,receipt['files'][name],True)
        b = collect(independent+'Sales.csv',proof['outputs']['Sales.csv'],False)
        assert a==b, (order,len(a),len(b))
    return stock


def table(header,data):
    stream = io.StringIO(newline='')
    w = csv.writer(stream,lineterminator='\n')
    w.writerow(header.split())
    w.writerows(data)
    return stream.getvalue()


def summary(pair,held):
    result = []
    for (w,f,m),c in sorted(counts.items()):
        scope = {k for k in pair if k[:2]==(f,m) and dt.fromisoformat(k[2])>=START[w]}
        passed = {k for k in scope if quotes[k]['status']=='ok'}
        before = {k for k in passed if dt.fromisoformat(quotes[k]['exit']) < dt.fromisoformat(k[2])+24*H}
        at24 = {k for k in passed if dt.fromisoformat(quotes[k]['exit']) == dt.fromisoformat(k[2])+24*H}
        checkable = passed-before
        eligible = {k for k in checkable if quotes[pair[k]]['status']=='ok'}
        potential = eligible-at24
        assert all(quotes[k]['reason']=='time' for k in potential)
        result.append((w,f,m,c['daily_cash'],c['passive_SOL'],c['joined_sales'],c['prior_close'],c['prior_open'],
             c['possible'],len(scope),len(passed),len(before),len(at24),len(checkable),len(potential),
             len(scope&held.keys()),len(potential&held.keys())))
    return table('window feed micro daily_cash passive_SOL daily_sales daily_close daily_open possible repeated '
                 'first_ok stop_before_24 stop_24 shadow_checks both_survived held_records held_both',result)


def emit(name,value):
    file = HERE/name
    data = value.encode('utf8')
    if sys.argv[1:]==['--save'] and not file.exists():
        with file.open('xb') as out:
            out.write(data)
    if file.exists():
        assert data==file.read_bytes()
    print(name,hashlib.sha256(data).hexdigest())


if __name__=='__main__':
    conventions()
    pair = repeats()
    held = index(pair)
    overview = summary(pair,held)
    print(overview,len(pair),len(held),Counter(v[0] for v in held.values()),Counter(v[2] for v in held.values()))
    emit('Held.csv',table('feed micro decision symbol cap source line status',
         ((*k,'0.62',*held[k]) for k in sorted(held))))
    emit('Coverage.csv',overview)
    emit('Pins.json',json.dumps(pins,indent=2,sort_keys=True)+'\n')
