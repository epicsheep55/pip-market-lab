"""PIP-410. Reconstruct fixed failed-submission limits using sealed ledgers only."""
from decimal import Decimal as D, Inexact, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
from pathlib import Path
from runpy import run_path
import csv, json, sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent/'round51'
PIN = '1a85be6d56c9410f69603f4da1861591fbdfef46bcc93e06aa5428558b328de6'
OWNERS = dict(impulse='bind', separation='ledger', breadth='gates', efficiency='gain',
              range_room='debits', reversal='trace', churn='events', distance='challenge', critic='audit')
CASES = tuple(product(('full','restart'),('kucoin','binance'),(0,200,600,30000)))
FEES = (600,30000)


def sha(blob):
    return sha256(blob).hexdigest()


def pack(doc):
    return (json.dumps(doc, sort_keys=True, indent=2, allow_nan=False)+'\n').encode('ascii')


def manifest():
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and len(sys.argv)==1 and sys.version_info[:2]==(3,12)):
        raise SystemExit('Use Python 3.12 -B -I -S without arguments')
    old = (PRIOR/'Release.json').read_bytes()
    assert sha(old)==PIN
    sources = {n:sha((PRIOR/n).read_bytes()) for n in ('Accounts.csv','Reviews.csv','Sales.csv')}
    assert all(json.loads(old)['files'][k]==v for k,v in sources.items())
    files = ['Plan.md','check.py'] + [f'{k}/{v}.py' for k,v in OWNERS.items()]
    return pack(dict(task='PIP-410',prior=PIN, sources=sources, cases=CASES, failed_micro=FEES,
                     method={n:sha((HERE/n).read_bytes()) for n in files}))


def preflight():
    mods = {k:run_path(str(HERE/k/(v+'.py'))) for k,v in OWNERS.items()}
    audit = mods['churn']['audit']
    tests = {k:m['tests'](audit) if k=='distance' else m['tests']() for k,m in mods.items()}
    assert all(type(v) is int and v>0 for v in tests.values())
    events = mods['churn']['examples']()
    result = audit(events)
    assert result['paid_micro'] in FEES and result['charged']==1
    assert result['cash_micro'] == 8_000_000-result['paid_micro']
    sample = pack(dict(synthetic=True, linked_to_archive=False, authority=False, events=events, ledger=result))
    return mods, tests, sample


def key(r):
    return r['window'],r['feed'],int(r['micro'])


def bounds(mods, account, reviews, sales, charge):
    window,feed,micro = key(account)
    cash, fee = D(account['cash']), D(charge)/1_000_000
    row = dict(window=window, feed=feed, micro=micro, fee_micro=charge, sales=len(sales), cash=cash)
    row.update(mods['efficiency']['bound'](cash,charge))
    row.update(mods['breadth']['bound'](reviews,charge))
    row.update(mods['range_room']['bound'](sales,charge))
    gain, gate, debit = [row[k+'_max'] for k in ('gain','gate','debit')]
    assert 0<=gate<=debit and 0<=row['gate_slack']<=row['debit_slack']
    assert row['gain_first']==(0 if gain is None else gain+1)
    assert row['net']==cash-8 and (gain is None)==(cash<=8)
    if gain is not None:
        assert 0 < row['margin'] == cash-8-gain*fee <= fee
    # The looser test is just an inequality against original balances.
    # Never infer a trade or settlement from an altered review cap.
    failed = next(s for s in sales if s['entry']==row['debit_first'])
    prior = next(r for r in reviews if r['decision']==failed['decision'])
    row['debit_needed'] = D(failed['debit'])
    row['debit_cap_at_first_failure'] = min(D('.62'),(D(prior['available'])-(debit+1)*fee)/10)
    assert row['debit_cap_at_first_failure'] < row['debit_needed']
    guaranteed = row['guaranteed'] = None if gain is None else min(gain,gate)
    row['upper'] = None if gain is None else min(gain,debit)
    walk = mods['reversal']['walk']
    def trace(n):
        event = walk(reviews,sales,charge,n)
        if n>gate:
            assert event['status']=='changed' and event['cash'] is None
        else:
            assert event['cash']==cash-n*fee and event['first']==''
            assert event['status']==('gain' if event['cash']>8 else 'no_gain')
        return event
    trace(gate)
    assert trace(gate+1)['first']==row['gate_first']
    row['last_gain_cash'] = None if guaranteed is None else trace(guaranteed)['cash']
    first = trace(0 if guaranteed is None else guaranteed+1)
    assert first['status'] in ('no_gain','changed')
    row.update(boundary=first['status'], boundary_at=first['first'], boundary_cash=first['cash'])
    return row


def encode(rows):
    buf = StringIO(newline='')
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]), lineterminator='\n')
    writer.writeheader()
    for r in rows:
        assert r.keys()==rows[0].keys()
        writer.writerow({k:format(v,'f') if type(v) is D else v for k,v in r.items()})
    return buf.getvalue().encode('ascii')


def build():
    frozen = manifest()
    assert (HERE/'Frozen.json').read_bytes()==frozen
    mods, tests, sample = preflight()
    accounts,reviews,sales = mods['impulse']['load'](PRIOR)
    assert len(accounts)==16 and len(reviews)==19488 and len(sales)==1191
    assert all(set(map(key,rows))==set(CASES) for rows in (accounts,reviews,sales))
    rows = []
    with localcontext(prec=90) as ctx:
        ctx.traps[Inexact] = True
        for k in CASES:
            account, = (a for a in accounts if key(a)==k)
            dates, lots = ([r for r in group if key(r)==k] for group in (reviews,sales))
            mods['separation']['reconcile'](account,dates,lots)
            assert mods['reversal']['walk'](dates,lots,0,1)['cash']==D(account['cash'])
            for charge in FEES:
                rows.append(bounds(mods,account,dates,lots,charge))
    raw = encode(rows)
    independent = mods['critic']['check'](PRIOR,rows)
    assert len(rows)==32 and raw==encode(rows) and frozen==manifest()
    files = {'Results.csv':raw,'Example.json':sample}
    meta = dict(task='PIP-410', frozen=sha(frozen), prior=PIN, owners=['costs',*OWNERS],
                synthetic=tests, independent=independent, accounts=len(accounts), reviews=len(reviews),
                sales=len(sales), cases=len(rows), preexisting_losses=sum(r['gain_max'] is None for r in rows),
                open_count_intervals=sum(r['guaranteed']!=r['upper'] for r in rows),
                files={n:sha(v) for n,v in files.items()}, live_authority=False, new_trades=0)
    return files,meta


def release(meta):
    return pack(dict(**meta, review=sha((HERE/'Review.md').read_bytes())))


if __name__=='__main__':
    files,meta = build()
    for name,data in files.items():
        assert (HERE/name).read_bytes()==data, name
    raw = release(meta)
    assert (HERE/'Release.json').read_bytes()==raw
    print('PIP-410 verified',meta['cases'],'bounds,',sum(meta['synthetic'].values()),'synthetic checks')
    print('Release SHA-256',sha(raw))
