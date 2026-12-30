"""PIP-372. Four fixed UTC partitions of the verified PIP-365 rows."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta
from decimal import Decimal as D
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parents[1]/'ideas/round39'
SCOPE = '07bbc465928649dabadafa9a18b6050352d66ba3ff10cbaffacdea923c72abb4'
PIN = 'dcc8f6604db197470b5f695e4029b87be5bd11a195aea0c2f15b890cabc0721b'
NAMES = ('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
WINS,FEEDS,FEES,PHASES,GROUPS = ('full','restart'),('kucoin','binance'),('0','200'),('00','06','12','18'),('all','other')
CASES = tuple(product(WINS,FEEDS,FEES,PHASES,GROUPS))
OWNERS = ('breadth','extension','median_day','critic','horizons','peer_drop','concentration','drawdown','omit_jump')
H = timedelta(hours=1)
START,RESTART,END = (datetime.fromisoformat(d+'T00:00Z') for d in ('2025-08-01','2026-08-01','2026-12-01'))


def need(value,why):
    if not value:
        raise ValueError(why)


def digest(blob):
    return sha256(blob).hexdigest()


def packed(obj):
    return (json.dumps(obj,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')


def data(name,pin):
    path = PRIOR/name
    need(path.resolve()==path and path.is_relative_to(PRIOR),'wrong root')
    raw = path.read_bytes()
    need(digest(raw)==pin,'changed '+name)
    return raw


def read(raw):
    table = csv.DictReader(StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    need(table.fieldnames and len(set(table.fieldnames))==len(table.fieldnames),'header')
    for row in table:
        need(None not in row and None not in row.values(),'ragged row')
        yield row


def average(terms):
    values = list(terms)
    return sum(values,F(0))/len(values) if values else None


def iso(t):
    return t.strftime('%Y-%m-%dT%H:00Z')


def money(m):
    return F(m['credit'])-F(m['debit'])


def inputs():
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and
         sys.dont_write_bytecode and __debug__, 'Python 3.12 -B -I -S required')
    need(digest((HERE/'Scope.md').read_bytes())==SCOPE,'precommit changed')
    prior = json.loads(data('Agreement.json',PIN))
    need(prior['passed'] is False and prior['portfolio'] is False and prior['new_market_evidence']==0 and
         prior['verified']['missing']==prior['verified']['unresolved']==0,'prior result or coverage changed')
    freeze = json.loads(data('Freeze.json',prior['freeze']))
    receipt = json.loads(data('breadth/Receipt.json',freeze['inputs']['progress50/ideas/round39/breadth/Receipt.json']))
    need(receipt['late']==receipt['gaps']==0 and prior['schedule']==receipt['files']['Schedule.csv']
         and not list(read(data('breadth/Late.csv',receipt['files']['Late.csv']))),'clock omissions')
    critic = json.loads(data('critic/Receipt.json',prior['critic']))
    for name,pin in critic['files'].items():
        data('critic/'+name,pin)
    schedule = {}
    for r in read(data('breadth/Schedule.csv',prior['schedule'])):
        k = r['feed'],r['decision']
        need(k not in schedule,'duplicate nomination')
        schedule[k]=r
    need(len(schedule)==prior['verified']['nominations']==1780,'schedule coverage')
    files = {name:data(name,pin) for name,pin in prior['files'].items()}
    offers = defaultdict(dict)
    states = Counter()
    for r in read(files['Terms.csv']):
        k = r['feed'],r['micro'],r['decision']
        coin = r['symbol']
        need(coin in NAMES and coin not in offers[k] and r['status'] in ('ok','close','open'),'invalid offer')
        offers[k][coin]=r
        states[r['status']]+=1
        if r['status']=='ok':
            d = datetime.fromisoformat(r['decision'])
            e = datetime.fromisoformat(r['exit'])
            need(r['entry']==iso(d+H) and iso(e)==r['exit'] and
                 ((r['reason']=='time' and e==d+25*H) or
                  (r['reason']=='stop' and d+H<=e<d+25*H)), 'sale chronology')
            need(money(r)==F(r['net']) and 0<F(r['debit'])<=F('.62') and F(r['credit'])>0,'settled amount')
        else:
            need(all(not r[k] for k in ('entry','exit','net','gross','credit','debit')),'refusal is not a sale')
    need(dict(states)==prior['types'] and states.total()==24920,'incomplete terms')
    rows = []
    for r in read(files['Decisions.csv']):
        feed,micro,t = r['feed'],r['micro'],r['decision']
        d = datetime.fromisoformat(t)
        need(START<=d and d+25*H<END and iso(d)==t and t[11:13] in PHASES and
             r['restart']==str(int(d>=RESTART)) and feed in FEEDS and micro in FEES,'wrong decision clock')
        need(r['symbol']==schedule[feed,t]['symbol'] and r['restart']==schedule[feed,t]['restart'],'wrong pick')
        offers_at_d = offers.pop((feed,micro,t))
        chosen = r['symbol']
        need(set(offers_at_d)==set(NAMES) and r['status']==offers_at_d[chosen]['status']
             and r['missing']==r['unresolved']=='0','unavailable offer')
        peers = [s for s in NAMES if s!=chosen and offers_at_d[s]['status']=='ok']
        need(len(peers)==int(r['peers']) and peers==r['peer_symbols'].split() and peers,'missing peers')
        r.update(phase=t[11:13], parity=str((d-START).days%2), terms=offers_at_d,
                 picked=None,peer=None,diff=None)
        if r['status']=='ok':
            pick = money(offers_at_d[chosen])
            peer = average(money(offers_at_d[s]) for s in peers)
            need(r['category']=='matched' and pick==F(r['pick_net']) and
                 abs(F(r['peer_net'])-peer)<=F(1,2*10**15) and
                 abs(F(r['gap'])-(pick-peer))<=F(1,2*10**15),'rounded peer check')
            r.update(picked=pick,peer=peer,diff=pick-peer)
        else:
            need(r['category']=='refused' and not r['pick_net'] and not r['gap'],'excluded nominee')
        rows.append(r)
    need(len(rows)==3560 and sum(r['picked'] is not None for r in rows)==1901 and not offers,'records')
    summary = {(r['window'],r['feed'],r['micro']):r for r in read(files['Summary.csv'])}
    return prior,summary,rows


def collect(rows):
    groups = {k:[] for k in CASES}
    for r in rows:
        if r['picked'] is None:
            continue
        for w in (WINS if r['restart']=='1' else ('full',)):
            for group in (GROUPS if r['symbol']!='ZEC' else ('all',)):
                groups[w,r['feed'],r['micro'],r['phase'],group].append(r)
    for obs in groups.values():
        obs.sort(key=lambda r:r['decision'])
    return groups


def stats(rows):
    result = {'n':len(rows),'wins':sum(r['diff']>0 for r in rows),
              'cash_wins':sum(r['picked']>0 for r in rows)}
    for field in ('picked','peer','diff'):
        result[field] = str(average(r[field] for r in rows)) if rows else None
    return result


def reconcile(prior,summary,groups):
    for w,f,m,g in product(WINS,FEEDS,FEES,GROUPS):
        all_rows = [r for h in PHASES for r in groups[w,f,m,h,g]]
        ref = summary[w,f,m]
        truth = prior['comparisons']['|'.join((w,f,m))]['exact' if g=='all' else 'no_zec']
        need(len(all_rows)==int(ref['matched' if g=='all' else 'nonzec_matched']), 'incomplete partition')
        for name,field in (('pick_net','picked'),('peer_net','peer'),('gap','diff')):
            need(F(truth[name])==average(r[field] for r in all_rows), 'prior mean mismatch')
        need(F(truth['median_gap'])==median(r['diff'] for r in all_rows),'prior median mismatch')
        if g=='all':
            need(sum(r['diff']>0 for r in all_rows)==int(ref['vs_peer_ahead']) and
                 sum(r['picked']>0 for r in all_rows)==int(ref['vs_cash_ahead']),'prior win count')

