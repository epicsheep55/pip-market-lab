"""Count calendar exposure in fixed historical ledgers. Never simulate a new wallet."""
import hashlib
import json
import random
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent
BASE=HERE.parent
SOURCE=BASE/'teams/solana_range'
LEDGER=SOURCE/'Results.json'
FILES=[HERE/'Plan.md', HERE/'measure.py', HERE/'checks.py', SOURCE/'Plan.md', SOURCE/'Schema.md']
LOCK=HERE/'Design.json'
MONTHS=tuple((year,month) for year in range(2024,2027) for month in range(1,13) if (2024,4)<=(year,month)<=(2026,11))
SETS={'continuous':MONTHS,'first':MONTHS[:16],'second':MONTHS[16:]}
RATES={'standard':50,'stress':150}
FEE=306450000
SETUP=4624177275
PRINCIPAL=62000000000
START=800000000000
def valid(flag,msg='input mismatch'):
    if not flag:raise ValueError(msg)
def sha(v):return hashlib.sha256(v).hexdigest()
def canon(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode('ascii')
def get(path):
    valid(path==path.resolve() and path.is_relative_to(BASE) and path.is_file() and 0<path.stat().st_size<=35_000_000,'file missing')
    return path.read_bytes()
def bound(path,h):
    valid(re.fullmatch('[0-9a-f]{64}',h))
    b=get(path);valid(sha(b)==h,'digest mismatch')
    def unique(pairs):
        o=dict(pairs);valid(len(o)==len(pairs))
        return o
    def fail(v):raise ValueError('integer ledgers only')
    return json.loads(b,object_pairs_hook=unique,parse_float=fail,parse_constant=fail)
def save(f,x):
    b=canon(x)
    valid(f==f.resolve() and f.parent==HERE)
    if not f.exists():
        with f.open('xb') as fp:fp.write(b)
    valid(get(f)==b)
    return sha(b)
def pin():
    return {p.relative_to(BASE).as_posix():sha(get(p)) for p in FILES}
def integer(v):
    valid(type(v)is int)
    return v
def month(t):
    valid(integer(t)%3600==0)
    d=datetime.fromtimestamp(t,timezone.utc)
    return (d.year,d.month)
def by_month(account,calendar,bps):
    n=integer(account['bought']);m=integer(account['sold'])
    missing=integer(account['funding_gates']['missing_fill'])
    valid(missing>=0 and 0<=m<=n==len(account['trades']))
    valid(account['status'] in ('unresolved','resolved'))
    if account['status']=='unresolved':
        valid(n==m+1 and account['net'] is None and account['closing']is None)
        return None
    valid(m==n)
    seen=set(); cash=START; last=0; nets=dict.fromkeys(calendar,0)
    for trade in account['trades']:
        side=trade['symbol']
        depart=trade['entry'];end=trade['exit']
        valid(side in ('PYTHUSDT','RAYUSDT','JUPUSDT') and month(depart)in nets and month(end)in nets and last<depart<end)
        valid(end-depart<=48*3600 and trade['reason']in ('time','stop'))
        deposit=0 if side in seen else SETUP
        debit=PRINCIPAL+FEE+deposit
        valid(integer(trade['deposit'])==deposit and integer(trade['debit'])==debit and 10*debit<=cash)
        opened=integer(trade['entry_price']);amount=integer(trade['exit_price'])
        valid(opened>0 and amount>0)
        gross=100000*((620000*(10000-bps)**2*amount)//(10000**2*opened))
        net=gross-debit-FEE
        valid(integer(trade['gross'])==gross and integer(trade['net'])==net)
        nets[month(end)]+=net
        cash+=net;seen.add(side);last=end
    valid(integer(account['net'])==sum(nets.values())==cash-START and integer(account['closing'])==integer(account['cash'])==cash)
    valid(integer(account['fees'])==2*m*FEE and integer(account['deposits'])==len(seen)*SETUP)
    if missing:return None
    return list(nets.values())
def signs(series):
    return dict(positive=sum(t>0 for t in series),zero=series.count(0),negative=sum(t<0 for t in series))
def single(series):
    valid(len(series)in (16,32))
    total=sum(series)
    best_pair=max(0,max(a+b for a,b in zip(series,series[1:])))
    return dict(months=series,actual=total,month_signs=signs(series),without_top=total-max(0,max(series)),
                without_two=total-best_pair,erasers=sum(v>=total for v in series)if total>0 else 0)
def compare(a,b):
    if a is None or b is None:return dict(available=False,missing_recovery=a is None,missing_continuation=b is None)
    valid(len(a)==len(b) and all(type(x)is int for x in a+b))
    series=[a,b,[v-u for v,u in zip(a,b)]]
    tables=[single(z) for z in series]
    rng=random.Random(19)
    k=len(a)//2
    blocks=[[x+y for x,y in zip(row[::2],row[1::2])]for row in series]
    shifted=[[]for _ in range(3)]
    for _ in range(10000):
        sample=[rng.randrange(k)for _ in range(k)]
        for acc,figures in zip(shifted,blocks,strict=True):
            acc.append(sum(figures[j]for j in sample))
    beats=0
    for x,y,z in zip(*shifted,strict=True):
        valid(x-y==z)
        beats+=x>0 and z>0
    for info,series in zip(tables,shifted,strict=True):
        series.sort()
        info.update(replay_signs=signs(series),order_statistics=[series[j-1]for j in (500,5000,9500)])
    return dict(available=True,recovery=tables[0],continuation=tables[1],difference=tables[2],both=beats)
def calculate(doc):
    out={}
    for window,calendar in SETS.items():
        for rate,bps in RATES.items():
            out[window+'/'+rate]=compare(*[by_month(doc['accounts'][f'{window}/{rate}/{rule}/all'],calendar,bps)
                       for rule in ('recovery','continuation')])
    return out
def run(args):
    if args==['seal']:
        valid(not LEDGER.exists() and not (BASE/'solana_history/Source-design.json').exists() and not LOCK.exists())
        print('seal',save(LOCK,dict(at=time.time_ns(),code=pin())))
        return
    p,r,source,seal=args
    design=bound(LOCK,p);valid(design['code']==pin())
    meta_path=BASE/'solana_history/Source-design.json'
    meta=json.loads(get(meta_path))
    valid(design['at']<meta['at'] and meta['data']['code']==seal)
    doc=bound(LEDGER,r)
    valid(doc['input']==source and doc['seal']==seal)
    result=calculate(doc)
    valid(sha(get(LEDGER))==r and sha(get(LOCK))==p and design['code']==pin())
    print('verified',save(HERE/'Comparison.json',dict(source=source,method=seal,ledger=r,design=p,cases=result)))
    for k,v in result.items():
        print(k,[(v[x]['actual'],v[x]['without_top'],v[x]['without_two'])for x in ('recovery','continuation','difference')],v['both'])if v['available']else print(k,'unavailable')
if __name__=='__main__':
    valid(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__)
    run(sys.argv[1:])
