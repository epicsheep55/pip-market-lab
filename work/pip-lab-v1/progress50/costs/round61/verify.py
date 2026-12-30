"""PIP-431. Read-only verification of the original PIP-426 holdings and drawdowns."""
from collections import Counter
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from pathlib import Path
from runpy import run_path
import csv, json, sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1]/'ideas/round59'
PIN = '8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb'
OWNERS = dict(impulse='archive',breadth='bars',efficiency='mark',reversal='exit',
              separation='ledger',range_room='episodes',churn='hidden',distance='challenge',critic='audit')
START = {'full':'2025-08-01T00:00Z','restart':'2026-08-01T00:00Z'}
END = '2026-12-01T00:00Z'


def sha(raw):
    return sha256(raw).hexdigest()


def decimal_string(value):
    if type(value) is not D or not value.is_finite():
        raise TypeError('Expected a finite decimal')
    return format(value,'f')


def pack(value):
    return (json.dumps(value,indent=2,sort_keys=True,default=decimal_string,allow_nan=False)+'\n').encode('ascii')


def manifest():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated
            and sys.dont_write_bytecode and len(sys.argv)==1):
        raise SystemExit('Use Python 3.12 -B -I -S without arguments')
    raw = (PRIOR/'Agreement.json').read_bytes()
    assert sha(raw)==PIN
    old = json.loads(raw)
    inputs = {n:old['files'][n] for n in ('Accounts.csv','Sales.csv')}
    inputs['recovery/Hours.csv'] = old['hours']
    inputs['../../../teams/quantity_hold/Rules.json'] = old['rules']
    assert all(sha((PRIOR/k).read_bytes())==v for k,v in inputs.items())
    names = ['Plan.md','walker.py','verify.py']+[f'{k}/{v}.py' for k,v in OWNERS.items()]
    names += sorted(f'distance/{p.name}' for p in (HERE/'distance').iterdir()
                    if p.is_file() and p.name!='challenge.py')
    return pack(dict(task='PIP-431',agreement=PIN,inputs=inputs,
                     method={n:sha((HERE/n).read_bytes()) for n in names}))


def preflight():
    mods = {k:run_path(str(HERE/k/(v+'.py'))) for k,v in OWNERS.items()}
    walk = run_path(str(HERE/'walker.py'))['walk']
    tests = {k:m['tests'](walk) if k=='distance' else m['tests']() for k,m in mods.items()}
    assert all(type(n) is int and n>0 for n in tests.values())
    return mods,walk,tests


def key(row):
    return row['window'],row['feed'],row['micro']


def study(mods,walk,account,lots,bars,rules):
    window,feed,micro = key(account)
    book = mods['separation']['reconcile'](account,lots)
    trace = walk(lots,bars,rules,START[window])
    if trace['problem']:
        hold = {n:trace[n] for n in ('problem','missing','invalid','unresolved','outstanding_debit','remaining_cash')}
        raise ValueError('Incomplete path, no result',key(account),hold)
    events,exits = trace['events'],trace['exits']
    assert trace['remaining_cash']==book['cash']==events[-1]['equity']
    assert trace['outstanding_debit']==trace['missing']==trace['invalid']==trace['unresolved']==0
    assert len(exits)==len(lots)==book['sales']
    assert trace['marks']==sum(v['hours'] for v in exits.values())==len(events)-len(lots)-1
    types = Counter(v['kind'] for v in exits.values())
    assert types['touch']+types['gap']==book['stops']
    assert all(v['hours']+v['delay']<=72 for v in exits.values())
    worst = book['worst_stop']
    if worst:
        worst.update(exits[worst['decision']])
        assert worst['loss']==sum(worst[k] for k in ('gross_loss','drag','commissions','fixed'))
    settled = mods['range_room']['measure']([e for e in events if e['kind']!='mark'],END)
    marked = mods['range_room']['measure'](events,END)
    hidden = mods['churn']['measure'](events,marked['trough'])
    assert marked['drop']>=settled['drop']==book['drawdown']==account['drawdown']
    assert marked['drop']>=hidden['open_drop']>=hidden['lot_loss']>=0
    assert marked['drop']==sum(hidden[k] for k in ('prior_settled','paper_peak','current_loss'))
    row = dict(window=window,feed=feed,micro=micro,cash=book['cash'],sales=len(lots),stops=book['stops'],
               gaps=types['gap'],touches=types['touch'],timed=types['time'],worst_stop=worst,
               marks=trace['marks'],missing=trace['missing'],invalid=trace['invalid'],unresolved=trace['unresolved'],
               outstanding_debit=trace['outstanding_debit'],settled=settled,marked=marked,hidden=hidden,
               extra=marked['drop']-settled['drop'],open_exceeds=hidden['open_drop']>settled['drop'],
               lot_exceeds=hidden['lot_loss']>settled['drop'],path_sha256=sha(pack(events)))
    return row,events


def summary(rows):
    table = []
    for r in rows:
        line = {k:r[k] for k in ('window','feed','micro','sales','marks','stops','cash','extra')}
        for path in ('settled','marked'):
            ep = r[path]
            for k in ('drop','pct','fall_hours','recovery','underwater_hours','censored'):
                line[path+'_'+k] = round(ep[k],8) if k=='pct' else ep[k]
            for role in ('peak','trough'):
                for field in ('at','kind','equity'):
                    line[path+'_'+role+'_'+field] = ep[role][field]
        for k in ('open_drop','lot_loss','prior_settled','paper_peak','current_loss'):
            line[k] = r['hidden'][k]
        for k in ('loss','symbol','entry','exit','hours','delay'):
            line['stop_'+k] = r['worst_stop'][k] if r['worst_stop'] else ''
        for k in ('missing','invalid','unresolved','outstanding_debit'):
            line[k] = r[k]
        table.append(line)
    buffer = StringIO(newline='')
    writer = csv.DictWriter(buffer,fieldnames=list(table[0]),lineterminator='\n')
    writer.writeheader()
    for line in table:
        writer.writerow({k:decimal_string(v) if type(v) is D else v for k,v in line.items()})
    return buffer.getvalue().encode('ascii')


def build():
    frozen = manifest()
    assert (HERE/'Frozen.json').read_bytes()==frozen
    mods,walk,tests = preflight()
    accounts,sales,rules = mods['impulse']['load'](PRIOR)
    bars = mods['breadth']['load'](PRIOR,sales)
    rows,paths = [],[]
    with localcontext(prec=64):
        for account in accounts:
            lots = [s for s in sales if key(s)==key(account)]
            row,path = study(mods,walk,account,lots,bars,rules)
            rows.append(row)
            paths.append(path)
    assert len(rows)==8 and sum(r['sales'] for r in rows)==420
    before = pack(rows)
    independent = mods['critic']['check'](PRIOR,rows,paths)
    assert before==pack(rows) and all(r['path_sha256']==sha(pack(path)) for r,path in zip(rows,paths,strict=True))
    unique = {(r['feed'],e['symbol'],e['hour']) for r,path in zip(rows,paths,strict=True)
              for e in path if e['kind']=='mark'}
    counts = {k:sum(r[k] for r in rows) for k in ('sales','marks','stops','gaps','touches','timed',
              'missing','invalid','unresolved','open_exceeds','lot_exceeds')}
    counts.update(accounts=len(rows),distinct_mark_bars=len(unique),distinct_held_bars=len(bars),
                  deeper=sum(r['extra']>0 for r in rows))
    result = dict(task='PIP-431',source='PIP-426',agreement=PIN,counts=counts,accounts=rows,
                  new_trades=0,live_authority=False,marked_value_is_cash=False,
                  time='UTC opening-hour labels, at is confirmation. Unknown stop instant confirmed at bar end.',
                  units='USD. pct measures the dollar-worst episode against its own peak. loss_pct uses debit.')
    files = {'Results.json':pack(result),'Summary.csv':summary(rows)}
    meta = dict(task='PIP-431',frozen=sha(frozen),owners=['costs',*OWNERS],tests=tests,
                independent=independent,files={k:sha(v) for k,v in files.items()},counts=counts,
                new_trades=0,live_authority=False)
    assert frozen==manifest()
    return files,meta


def release(meta):
    return pack(dict(**meta,review=sha((HERE/'Review.md').read_bytes())))


if __name__=='__main__':
    files,meta = build()
    for name,raw in files.items():
        assert (HERE/name).read_bytes()==raw,name
    raw = release(meta)
    assert (HERE/'Release.json').read_bytes()==raw
    print('PIP-431 verified',meta['counts'],'synthetic checks',sum(meta['tests'].values()))
    print('Release SHA-256',sha(raw))
