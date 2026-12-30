"""Strict gate and coverage-only checker for explicitly released Depth packets.

No readers or APIs. Each supplied item must be (public label, approved SHA-256,
original bytes). Hashes must be provided separately by the releasing authority.
Verifying them cannot establish that the underlying observations were timely.
"""
from collections import Counter
from datetime import datetime,timezone
from hashlib import sha256
from itertools import product
import json
from depth_bounds import Interior,P,chain,pair,Unsupported,positive,need


TIMES=('00:20','02:20','04:00','06:20','08:20','10:00','12:20','14:40','16:20')
LABELS=tuple(str(i)+part for i in range(1,10)for part in 'ab')
TOKENS=('JUP','RAY','PYTH')
PAIRS={tok+'-'+q:(tok,q) for tok,q in product(TOKENS,('USDC','WSOL'))}
PAIRS['WSOL-USDC']=('WSOL','USDC')


def pairs_no_repeats(seq):
    out={}
    for k,v in seq:
        need(k not in out,'duplicate JSON field')
        out[k]=v
    return out


def no_float(_):
    raise Unsupported('noninteger numeric literal')


def scheduled(label):
    t=datetime.fromisoformat('2026-12-27T'+TIMES[int(label[0])-1]+':00').replace(tzinfo=timezone.utc)
    return int(t.timestamp())+1020*(label[1]=='b')


def bind(released):
    """Accept sparse or prefix release, with explicit labels. Missing stays missing."""
    records={}
    hashes={}
    for label,approved,blob in released:
        need(label in LABELS and label not in records,'unknown or repeated packet')
        need(type(blob) is bytes and sha256(blob).hexdigest()==approved,'packet digest')
        x=json.loads(blob.decode('utf-8-sig'),object_pairs_hook=pairs_no_repeats,
                     parse_constant=no_float,parse_float=no_float)
        need(type(x)is dict and x.get('slot')==label,'misbound packet')
        need('clock' in x and 'bank' in x and 'pools' in x,'metadata')
        rent=x.get('rent')
        need(rent is None or (label=='1a' and positive(rent)),'misplaced rent')
        pools=x['pools']
        need(type(pools)is dict and set(pools)==set(PAIRS),'pool census')
        ok=0
        for name,rec in pools.items():
            need(type(rec)is dict and type(rec.get('ok'))is bool,'pool status')
            if not rec['ok']:
                need(type(rec.get('why'))is str and rec['why'].strip(),'missing reason')
                continue
            ok+=1
            need(type(rec.get('tick')) is int and positive(rec.get('spacing')),'tick type')
            need({rec.get('t0'),rec.get('t1')}==set(PAIRS[name]),'pool labels')
            need(positive(rec.get('sqrt')) and positive(rec.get('liquidity')),'curve')
            need(positive(rec.get('lower')) and positive(rec.get('upper')),'boundaries')
            need(type(rec.get('fee')) is int and 0<=rec['fee']<1_000_000,'fixed fee')
            for i in (0,1):
                dec=rec.get('d'+str(i))
                tok=rec['t'+str(i)]
                need(type(dec)is int and dec==(9 if tok=='WSOL' else 6),'decimals')
                need(positive(rec.get('usable'+str(i))),'vault')
        for k in ('clock','bank'):
            need(positive(x[k]) or (not ok and x[k] is None),'missing bank or time')
        if ok:
            delta=x['clock']-scheduled(label)
            need(-60<=delta<=92,'impossible time even with clock allowance')
        records[label]=x
        hashes[label]=approved
    return records,hashes


def one_path(snapshot,token,via,reverse,amount):
    """Count supported, refused and downstream legs without substituting zero."""
    path=[('WSOL-USDC','USDC','WSOL'),(token+'-WSOL','WSOL',token)] if via else [
        (token+'-USDC','USDC',token)]
    if reverse:
        path=[(pool,y,x) for pool,x,y in reversed(path)]
    flags=[]
    for pool,x,y in path:
        if amount is None:
            flags.append('unattempted')
            continue
        try:
            leg=Interior.from_pool(snapshot['pools'][pool],x,y)
            amount=leg.exact(amount)
            flags.append('priced')
        except Unsupported:
            amount=None
            flags.append('unsupported')
    return amount,flags


def coverage(released):
    data,hashes=bind(released)
    packets={}
    eligible=Counter()
    events=[]
    legs=Counter()
    matches=Counter()
    for label,record in data.items():
        packets[label]=sum(r['ok']for r in record['pools'].values())
    for index in range(1,10):
        a,b=f'{index}a',f'{index}b'
        if a not in data:
            continue
        first=data[a]
        second=data.get(b,{})
        have_second=b in data
        lag=None
        if have_second and first['clock'] and second['clock']:
            lag=second['clock']-first['clock']
        clocked=bool(lag is not None and 900<=lag<=1140 and first['bank'] and
                     second['bank'] and second['bank']>first['bank'])
        phases=('buy','same','later') if have_second else ('buy','same')
        for token in TOKENS:
            states={}
            for via in (False,True):
                record=pair(first,second,token,via)
                initial,flags=one_path(first,token,via,False,P)
                assert initial==record['buy']
                legs.update(flags)
                same,flags=one_path(first,token,via,True,initial)
                assert same==record['same']
                legs.update(flags)
                if have_second:
                    later,flags=one_path(second,token,via,True,initial if clocked else None)
                    assert later==record['later']
                    legs.update(flags)
                states[via]={p:record[p] is not None for p in phases}
                for p in phases:
                    eligible[p+'_observed']+=states[via][p]
                    eligible[p+'_possible']+=1
                events.append(dict(start=index,token=token,via=via,
                    coverage=states[via],chain_seconds=lag,clocked=clocked if have_second else None))
            for p in phases:
                matches[p+'_observed']+=int(states[False][p] and states[True][p])
                matches[p+'_possible']+=1
    assert sum(legs.values())==sum(9*(2+int(k[0]+'b' in data)) for k in data if k.endswith('a'))
    return dict(mode='coverage only',hashes=hashes,ok_pool_count=packets,
        available_readings=len(data),calendar=18,
        nominal_path_starts=54,nominal_timed_matches=27,
        pending_or_unreleased=[k for k in LABELS if k not in data],
        route_support=eligible,matched_support=matches,leg_occurrences=legs,events=events)
