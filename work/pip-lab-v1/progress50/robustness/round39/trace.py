"""PIP-366. Join a frozen calendar to already funded purchases. No simulated orders."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PINS = {
    'robustness/round39/Scope.md':'b5ce7e7f08888f81961336c3be8261765b38a119b8344ce29a02126be0f1809c',
    'robustness/round25/stress.py':'e85131d747c98d278f41e5e8d2aacef458645675927d5262ae264cc22ecade81',
    'robustness/round27/Comparison.csv':'3bf33a131c3adc7cf972f0c95e339285d48b1b436a4c5d314ad9544a89783d8c',
    'robustness/round29/Opportunities.csv':'058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e',
    'robustness/round35/Marks.csv':'66bfdbb5dc5de3f72e4a9bbd3fdfe1705b0fd5dc4884e4dbdb3919743f661ebd',
    'robustness/round37/Checks.json':'557f510cb0dff6d8f02c4f90e7e5506c8070bcab7a46f504cbfcda20394e684d',
    'robustness/round37/Delay.csv':'8b43803cba4c9fe9e450c2dbde7900f57b42f2fb5c7d81721d22a754384bac1d',
    'robustness/round37/Summary.csv':'5f26dad0e70e4b1f8bb56196f84c1a9ea69b5ae35e7ce2c7ce7d30d017708afa',
    'source/Choices.json':'ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c',
    'source/Picks.csv':'25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993',
    'source/Agreement.json':'a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3'
}
FEEDS = ('kucoin','binance')
FEES = ('0','200')
HOURS = (1,4,12,24)
OWNERS = ('breadth','extension','critic','drawdown','median_day','peer_drop',
          'omit_jump','horizons','concentration')


def need(ok,reason):
    if not ok:
        raise ValueError(reason)


def digest(blob):
    return sha256(blob).hexdigest()


def data(name):
    path = ROOT/name
    need(path.resolve()==path and path.is_relative_to(ROOT), 'outside lab')
    raw = path.read_bytes()
    need(digest(raw)==PINS[name], 'changed input '+name)
    return raw


def packed(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def table(rows):
    buf = StringIO(newline='')
    wr = csv.DictWriter(buf,tuple(rows[0]),lineterminator='\n')
    wr.writeheader()
    wr.writerows(rows)
    return buf.getvalue().encode('ascii')


def unique(rows,keys):
    index = {tuple(r[k] for k in keys):r for r in rows}
    need(len(index)==len(rows),'duplicate '+str(keys))
    return index


def calendar():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
         and sys.dont_write_bytecode, 'use Python 3.12 -B -I -S')
    for name in PINS:
        data(name)
    old = run_path(str(ROOT/'robustness/round25/stress.py'))
    decode = old['decode']
    _,_,(accounts,sales,reviews) = old['source']()
    def target(rows):
        return [r for r in rows if r['window']=='restart' and r['mode']=='daily'
                and r['signal']==r['execution']]
    accounts = unique(target(accounts),('signal','micro'))
    buys = unique(target(sales),('signal','micro','decision'))
    book = unique(target(reviews),('signal','micro','decision'))
    picks = unique(decode(data('source/Picks.csv')),('decision',))
    start = datetime.fromisoformat('2026-08-01T00:00Z')
    dates = [(start+timedelta(hours=6*i)).strftime('%Y-%m-%dT%H:%MZ') for i in range(488)]
    need(len(book)==1952 and len(accounts)==4 and len(buys)==140,'restart coverage')
    for feed in FEEDS:
        for micro in FEES:
            acc = accounts[feed,micro]
            need(acc['missing']==acc['unresolved']=='0' and int(acc['sales'])==35, 'incomplete case')
            for d in dates:
                rev = book[feed,micro,d]
                need(rev['symbol']==picks[d,][feed] and (rev['status']=='blank')==(not rev['symbol'])
                     and (rev['status']=='bought')==((feed,micro,d) in buys), 'review changed')
    delay = unique(decode(data('robustness/round37/Delay.csv')),('feed','decision','symbol','entry'))
    marks = unique(decode(data('robustness/round35/Marks.csv')),
                   ('feed','micro','decision','symbol','entry','horizon'))
    for (feed,micro,d),r in buys.items():
        need(r['symbol']==book[feed,micro,d]['symbol'] and d<r['entry']<=r['exit'], 'buyer changed')
        price = delay[feed,d,r['symbol'],r['entry']]
        r.update(c1=price['c1'],o1=price['o1'],marks={})
        for hour in HOURS:
            m = marks[feed,micro,d,r['symbol'],r['entry'],str(hour)]
            need(all(D(m[k])==D(r[k]) for k in ('units','debit','buy')) and
                 D(m['gross'])==D(r['units'])*(D(m['raw_exit'])-D(r['o1'])) and
                 D(m['net'])==D(m['credit'])-D(r['debit']),'mark changed')
            r['marks'][hour] = m
        need(m['reason']==r['reason'] and m['exit']==r['exit'] and
             all(D(m[k])==D(r[k]) for k in ('gross','net','sell','credit')), 'settlement changed')
    return dates,book,buys


def classification(row,opposing,active,other):
    d = row['decision']
    status,pick = opposing['status'],opposing['symbol']
    need((status=='bought')==(other is not None) and (status=='blank')==(not pick),
         'inconsistent purchase')
    need((status=='busy')==(bool(pick) and active is not None),'incorrect occupancy')
    if active is not None:
        need(active['decision'] < d <= active['exit'], 'invalid blocking position')
    if other is not None:
        need(other['symbol']==pick and other['decision']==d,'other selection changed')
        if pick==row['symbol']:
            need(other['entry']==row['entry'],'entry identity mismatch')
            return 'shared','',0
    if pick!=row['symbol']:
        return 'nomination',d,0
    if status=='busy':
        if active['pair']=='shared':
            return 'occupancy',active['decision'],1
        return 'occupancy',active['root'],int(active['depth'])+1
    reasons = {'late':'horizon','close':'size','open':'execution_price','cash':'cash'}
    need(status in reasons,'unavailable review')
    return reasons[status],d,0


def events():
    dates,book,buys = calendar()
    rows = []
    for micro in FEES:
        held = {}
        for d in dates:
            held = {feed:s for feed,s in held.items() if s['exit']>=d}
            next_held = {}
            for feed in FEEDS:
                rev = book[feed,micro,d]
                need((rev['status']=='busy')==(feed in held and bool(rev['symbol'])),'busy review')
                r = buys.get((feed,micro,d))
                if not r:
                    continue
                peer = FEEDS[1-FEEDS.index(feed)]
                other = book[peer,micro,d]
                active = held.get(peer)
                cause,root,depth = classification(r,other,active,buys.get((peer,micro,d)))
                r.update(other_pick=other['symbol'],other_status=other['status'],
                         active_decision=(active or {}).get('decision',''),
                         active_symbol=(active or {}).get('symbol',''),
                         active_exit=(active or {}).get('exit',''),
                         pair='shared' if cause=='shared' else 'unshared',
                         cause=cause,root=root,depth=str(depth))
                next_held[feed] = r
                rows.append(r)
            held.update(next_held)
    return rows


def amount(row):
    values = {'wait':D(row['units'])*(D(row['o1'])-D(row['c1']))}
    for h,m in row['marks'].items():
        for k in ('gross','net'):
            values[k+str(h)] = D(m[k])
        values['cost'+str(h)] = D(m['gross'])-D(m['net'])
    return values


def totals(rows,signed=False):
    result = defaultdict(D)
    for row in rows:
        sign = -1 if signed and row['signal']=='kucoin' else 1
        for k,v in amount(row).items():
            result[k] += sign*v
    return {k:str(v) for k,v in result.items()}


def key(r):
    return r['signal'], r['decision']


def broad(rows):
    # Chronological reconstruction allowing a link through a blank opposing review.
    history, groups = {}, defaultdict(list)
    for r in rows:
        if r['pair']=='shared':
            history[key(r)]=r['decision']
            continue
        opposite = FEEDS[1-FEEDS.index(r['signal'])]
        root = history[opposite,r['active_decision']] if r['active_decision'] else r['decision']
        history[key(r)] = root
        groups[root].append(r)
    return groups

