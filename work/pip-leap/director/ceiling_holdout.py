"""Public study 15-60, arithmetic ceiling only. No filesystem or network access.

Only a caller-authorized public normalization may enter this module. The producer
attests the frozen original leaders, eligibility, prices, times, quote identities,
and complete membership. The arithmetic cannot prove those source facts.
"""
from decimal import Decimal,InvalidOperation
from fractions import Fraction as F
from hashlib import sha256
import json
from math import prod

FIRST,LAST=15,60
TEAMS=frozenset('majors networks scaling defi ai infrastructure gaming payments memes'.split())
FEE=F(499,500)


def need(condition,message):
    if not condition:
        raise ValueError(message)


def clean_keys(seq):
    d={}
    for k,x in seq:
        need(k not in d,'duplicate object key')
        d[k]=x
    return d


def load_release(payload,digest):
    need(type(payload)is bytes and sha256(payload).hexdigest()==digest,'digest')
    x=json.loads(payload.decode('utf-8-sig'),object_pairs_hook=clean_keys,
                 parse_float=Decimal,parse_constant=lambda t:need(False,'nonfinite'))
    need(type(x)is dict and type(x.get('slots'))is list,'slot list')
    return x['slots']


def number(x):
    need(type(x)in (int,Decimal,str),'missing or binary price')
    try:
        n=Decimal(x)
    except InvalidOperation:
        raise ValueError('malformed price')from None
    need(n.is_finite() and n>0,'invalid price')
    return F(n)


def cell(group):
    name=group.get('category')
    q=group.get('quote')
    lead=group.get('leader')
    members=group.get('members')
    need(name in TEAMS and q in ('USDT','USDC'),'category or quote')
    need(type(members)is list and members,'empty passing set')
    marked={}
    unknown=[]
    family=set()
    for obj in members:
        symbol=obj.get('symbol')
        need(type(symbol)is str and symbol.endswith(q) and len(symbol)>len(q),'member quote')
        need(symbol.strip()==symbol and not any(c.isspace()for c in symbol),'bad symbol')
        need(symbol not in family,'duplicate within category')
        family.add(symbol)
        ask=number(obj.get('ask'))
        need('later_bid'in obj,'omit bid only via explicit null')
        if obj['later_bid']is None:
            unknown.append(symbol)
            continue
        bid=number(obj['later_bid'])
        marked[symbol]=100*(FEE*bid/ask-1)
    need(lead in family,'leader omitted')
    top=max(marked.values()) if marked else None
    witnesses=sorted(k for k,v in marked.items()if v==top)
    return dict(category=name,quote=q,leader=lead,size=len(family),count=len(marked),
                available_best=top,witness=witnesses,missing=sorted(unknown),exact=not unknown,
                full_ceiling=None if unknown else top,choices=len(family))


def full_mean(seq):
    values=list(seq)
    return sum(values,F(0))/len(values) if values and None not in values else None


def start_result(obs):
    phase=obs.get('status')
    groups=obs.get('groups')
    need(phase in ('complete','empty','invalid'),'status')
    need(type(groups)is list,'groups list')
    need(bool(groups)==(phase=='complete'),'status mismatch')
    clock=obs['start']
    if phase!='complete':
        mark=F(0) if phase=='empty' else None
        return dict(start=clock,status=phase,groups=[],full_ceiling=mark,
                    available_best=mark,choices=1 if phase=='empty' else None)
    # Eligibility is tied to the exact category. Neither the experiment nor
    # this price-only calculation imposes an extra one-use inventory limit.
    rows=[cell(g)for g in groups]
    need(len(set(r['category']for r in rows))==len(rows),'duplicated category')
    return dict(start=clock,status='complete',groups=rows,
                full_ceiling=full_mean(r['full_ceiling']for r in rows),
                available_best=full_mean(r['available_best']for r in rows),
                choices=prod(r['choices']for r in rows))


def judge(payload,digest,previous=None):
    slots=load_release(payload,digest)
    need(all(type(x)is dict and type(x.get('start'))is int for x in slots),'slot type')
    need(len(slots)<=LAST-FIRST+1,'too many starts')
    need([x['start']for x in slots]==list(range(FIRST,FIRST+len(slots))),'gap or repeated start')
    if previous is not None:
        prior=load_release(*previous)
        need(prior==slots[:len(prior)],'changed released prefix')
    starts=[start_result(x)for x in slots]
    final=len(slots)==LAST-FIRST+1
    exact=full_mean(x['full_ceiling']for x in starts) if final else None
    witness=full_mean(x['available_best']for x in starts) if final else None
    if exact is not None:
        need(exact==witness,'inconsistent result')
    verdict=('pending' if not final else
             'positive hindsight witness' if witness is not None and witness>0 else
             'no positive selection' if exact is not None and exact<=0 else
             'unresolved')
    if not final:
        # Report only coverage. Do not publish member-dependent interim values.
        starts=[dict(start=x['start'],status=x['status'],groups=[
            dict(category=g['category'],size=g['size'],supported=g['count'])for g in x['groups']])
            for x in starts]
    return dict(protocol='Ceiling-15.md',
                methods_sha256='b339be07499f449861b78d7607125128a7d96cb57c798f934a8885fca43c8d43',
                receipt=digest,unit='percentage points',starts=starts,
                received=len(slots),scheduled=46,
                empty=sum(x['status']=='empty'for x in slots),
                invalid=sum(x['status']=='invalid'for x in slots),
                original_occupied=sum(len(x['groups'])for x in slots),
                fully_observed=sum(all(m.get('later_bid')is not None for m in g['members'])
                                   for x in slots for g in x['groups']),
                ceiling=exact,available_witness=witness,verdict=verdict)
