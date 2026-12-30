"""PIP-464. Run only the two off-diagonal price paths after the frozen checks."""
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
d = runpy.run_path(str(HERE / 'diagonal.py'))
i = d['i']
DEMAND = '54e951c99e93e8c40c4fb685e4cc99bc3e30bfe71f32aeebfe2a2d25aa7e68de'
READY = '6962c35b370f41e27b3c9d305f88dadb469e3eb9071accb6ce8e3f5a0fa1d8be'
DIAGONAL = '1ada1760dbe9192a38f63d80c7933a4f3731b7bb377b0c48ba6d552430c9dba5'
CHECKS = {'diagonal.py':'47e1076b0b07b08d9cc9c5c503c61935754536b4d8c0ce65da5e582b122633d5',
          'inputs.py':'1b9a8949b51e49e61c96799155889ab49d8ecda1f4123aa45c99986f2d08d355',
          'critic/Challenge.json':'8a9e3c8ffffd04548b61aaa9ea28bfed0f3e8a2784a645988fcf2d79633780a3'}
FEEDS = i['FEEDS']
HOUR = 3600


def gate():
    for path,pin in CHECKS.items():
        i['check'](HERE/path, pin)
    e, starts, end, seq = i['init']()
    diagonal, original, cached = d['replay'](e, starts, end, seq)
    assert i['proof']('Diagonals.json',i['pack'](diagonal)) == DIAGONAL
    ready_file = i['DATA']/'Ready.json'
    i['check'](ready_file, READY)
    confirmed = i['load'](ready_file)['cases']
    demand, book = i['tape'](e, starts, end, seq)
    assert i['proof']('Demand.json',i['pack'](demand)) == DEMAND
    assert len(confirmed)==len(demand['paths'])==8
    hours, delta = tuple(i['ARCHIVES'])
    for p in demand['paths']:
        q = confirmed['|'.join(p[k] for k in ('signal','execution','window'))]
        assert p['count'] == q['keys'] and p['sha256']==q['sha256']
        assert p['sources'].get(hours,0) == q['recovery']
        assert p['sources'].get(delta,0) == q['delta'] and q['missing']==0
    # The account key carries the execution feed. The calendar is supplied independently.
    prices = e['Prices'](book,i['load'](i['RULES']))
    prices.cache.update(cached)
    return e,starts,end,seq,original,cached,prices


def totals(key, account, sales, reviews):
    n = Counter(r['status'] for r in reviews)
    assert n['bought']==account['sales']==len(sales)
    assert n['close']==account['refused_close'] and n['open']==account['refused_open']
    assert sum(n.values()) == sum(n[s] for s in ('blank','busy','late','close','open','bought'))
    assert not account['problem'] and not account['missing'] and not account['unresolved']
    assert not account['outstanding_debit'] and account['remaining_cash']==account['cash']
    out = dict(**key, reviews=len(reviews), **{k:n[k] for k in ('blank','busy','late','close','open')})
    for k in ('sales','stops','missing','unresolved','cash','gross','cost'):
        out[k] = account[k]
    out['best'] = account['cash'] - account['no_best']
    for k in ('no_best','top','no_asset','control','passive'):
        out[k] = account[k]
    return out


def tagged(key, row, seq, e):
    assert row['feed'] == key['execution'] and row['window'] == key['window'] and row['micro']==key['micro']
    sym, hold = seq[e['epoch'](row['decision'])]
    assert sym == row['symbol']
    values = {k:v for k,v in row.items() if k not in ('window','feed','micro','used')}
    return dict(**key, **values, hours=hold or '')


def compute():
    e, starts, end, seq, diagonal, cache, prices = gate()
    rows, sales, reviews, uses = [], [], [], []
    seen = set()
    for w,start in starts.items():
        for micro in (0,200):
            for s in FEEDS:
                for x in FEEDS:
                    key = dict(window=w, signal=s, execution=x, micro=micro)
                    account_key = w,x,micro
                    base = diagonal[account_key]
                    if x==s:
                        rows.append(totals(key,*base))
                        continue
                    first = len(prices.log)
                    result = e['account'](start,end,account_key,seq[s],d['control'](base[0]),prices)
                    a, sold, events, problem = result
                    if problem:
                        return {'Withheld.json':i['pack'](dict(**key,issue=problem,
                                outstanding=a['outstanding_debit'],remaining=a['remaining_cash']))}
                    assert len(events)==(end-start)//(6*HOUR)
                    rows.append(totals(key,a,sold,events))
                    sales.extend(tagged(key,r,seq[s],e) for r in sold)
                    reviews.extend(tagged(key,r,seq[s],e) for r in events)
                    for row in prices.log[first:]:
                        t = e['epoch'](row['decision'])
                        sym, hold = seq[s][t]
                        assert row['symbol']==sym and row['feed']==x and row['micro']==micro
                        ticket = x,micro,t,sym,row['cap'],hold
                        origin = 'original' if ticket in cache else 'cross_repeated' if ticket in seen else 'cross_new'
                        assert row['calculated']==int(origin=='cross_new')
                        assert row['status'] == prices.cache[ticket][0]
                        uses.append(dict(**key, decision=row['decision'], symbol=sym, cap=row['cap'],
                                         hours=hold, status=row['status'], origin=origin))
                        seen.add(ticket)
    counts = Counter(r['origin'] for r in uses)
    assert counts['cross_new']==len(prices.new)==len(prices.cache)-len(cache)
    assert len(rows)==16 and len(reviews)==9744 and len(sales)==sum(r['status']=='bought' for r in reviews)
    assert len(uses)==sum(r['status'] in ('close','open','bought') for r in reviews)
    return {name+'.csv':i['table'](data) for name,data in
            (('Results',rows),('Sales',sales),('Reviews',reviews),('Uses',uses))}


def confirm(create=False):
    files = compute()
    pins = {k:i['proof'](k,v,create) for k,v in files.items()}
    if 'Withheld.json' in pins:
        raise ValueError('Evidence missing. See Withheld.json.')
    counts = Counter(r['origin'] for r in i['read'](HERE/'Uses.csv'))
    summary = dict(id='PIP-464', freeze=i['FROZEN'], novelty=i['NOVEL'], demand=DEMAND,
                   ready=READY, diagonal=DIAGONAL, rules=i['TERMS'], old=i['RELEASE'],
                   code=i['sha']((HERE/'cross.py').read_bytes()), dependencies=CHECKS,
                   crossed_statuses=counts, files=pins, coverage=37920,
                   missing=0, unresolved=0, fresh_sales=0)
    return i['proof']('Run.json',i['pack'](summary),create), pins, dict(counts)


if __name__=='__main__':
    assert sys.argv[1:] in ([],['create'])
    print(confirm(len(sys.argv)==2))
