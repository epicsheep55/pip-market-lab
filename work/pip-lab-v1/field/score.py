"""Settled view of the two frozen signal checks. Never contacts a service."""
from pathlib import Path
from fractions import Fraction as F
import re,sys,time,math,decimal,json
import sample as s
from sample import ok,sha,get,clean,canon,write,HERE
PIN='2e917aae44dd9a33f62a1d25090ec7f2abb5d56964b68b2a5881d1adf8bb4abf'
SEQ=('a','0','b','1','2','3')
TICKET=620000
CAP=800000
D=1000000
COSTS=(('spread',1000,0),('standard',998,3100),('stress',995,6200))
def clock(n):return type(n)in (int,float)and math.isfinite(n)and n>0
def digest(h):return type(h)is str and bool(re.fullmatch('[0-9a-f]{64}',h))
def decimal_string(x):
    # Tiny tick values may have been normalized by Decimal to scientific notation.
    ok(type(x)is str and len(x)<52 and re.fullmatch(r'[0-9]{1,20}(?:\.[0-9]{1,16})?(?:E-(?:[1-9]|1[0-6]))?',x))
    v=decimal.Decimal(x)
    ok(v.is_finite()and v>0 and -16<=v.as_tuple().exponent<=0 and str(v)==x)
    return F(v)
def tick(arr,t):
    ok(type(arr)is list and len(arr)==5)
    z,*amounts=arr
    ok(type(z)is int and -1<=t-z/1000<=90)
    bid,ask,bq,aq=map(decimal_string,amounts)
    ok(bid<ask)
    return bid,ask,bq,aq
def verify_raw(stage,b,v,freeze):
    t0,t1=s.OFFSETS[stage]
    ok(stage==b['stage']==v['stage']and b['plan']==v['plan']==PIN and v['halt']is False)
    ok(clock(b['at'])and clock(v['done'])and freeze<b['at']<v['done']<t1 and b['at']>=t0)
    trail=v['attempts']
    actions=(['klines']*len(s.COINS) if stage in ('a','b')else (['exchangeInfo'] if stage in ('0','1') else [])+['ticker/24hr'])
    ok([r['method']for r in trail]==actions)
    then=b['at']
    for q in trail:
        ok(type(q['status'])is int and q['status']==200 and digest(q['digest']))
        ok(clock(q['at'])and clock(q['end'])and then<=q['at']<=q['end']<=v['done']and q['end']-q['at']<=9)
        then=q['end']
    if stage in ('a','b'):
        cutoff=s.START+(21600 if stage=='b'else 0)
        ok(v['asof']==cutoff and v['mood']==s.mood(cutoff)and set(v['bars'])==set(s.COINS))
        features={}
        for j,sym in enumerate(s.COINS):
            body=json.dumps(v['bars'][sym],separators=(',',':')).encode('ascii')
            ok(sha(body)==trail[j]['digest'],'bar response differs')
            try:features[sym]=s.parse_bars(v['bars'][sym],cutoff)
            except (ValueError,KeyError,TypeError):ok(v['notes'].get(sym)=='no full active week')
        ok(set(v['notes'])==set(s.COINS)-set(features))
        ok(v['priced']==list(features)and v['picks']==s.select(features,cutoff))
    else:
        ok(v['receipt']==then and set(v['ticks'])<=set(s.COINS))
        for q in v['ticks'].values():tick(q,then)
        if stage in ('0','1'):
            ok(set(v['min'])<=set(s.COINS))
            for val in v['min'].values():decimal_string(val)
    return v
def audit(stage,expected,freeze):
    ok(digest(expected))
    b=get(HERE/('began-'+stage+'.json'))
    raw=get(HERE/(stage+'.json'))
    ok(sha(raw)==expected and b==canon(clean(b))and raw==canon(clean(raw)))
    return verify_raw(stage,clean(b),clean(raw),freeze)
def load(prefix):
    lock=get(HERE/'Design.json')
    ok(sha(lock)==PIN and canon(clean(lock)['terms'])==canon(s.spec()))
    freeze=clean(lock)['frozen']
    ok(0<len(prefix)<=len(SEQ))
    info={}
    for key,h in zip(SEQ,prefix):
        if h=='missing':
            ok(time.time()>=s.OFFSETS[key][1]and not (HERE/(key+'.json')).exists())
            continue
        info[key]=audit(key,h,freeze)
    return info
def quote(sym,entry,exit):
    out=dict(symbol=sym,minimum=None,capacity='unknown',price='waiting',net={})
    if entry is None:return out
    if sym in entry['min']:
        value=decimal_string(entry['min'][sym])
        out.update(minimum=entry['min'][sym],capacity='above ceiling'if value*D>CAP else 'above ticket'if value*D>TICKET else 'minimum met only')
    if sym not in entry['ticks']:return out|dict(price='entry missing')
    q=entry['ticks'][sym]
    _,ask,_,size=tick(q,entry['receipt'])
    full=F(TICKET,D)/ask
    out.update(ask=q[2],ask_ms=q[0])
    if full>size:return out|dict(price='entry depth')
    if exit is None:return out|dict(price='waiting for sale')
    ok(entry['receipt']<exit['receipt'])
    if sym not in exit['ticks']:return out|dict(price='exit missing')
    z=exit['ticks'][sym]
    bid,_,depth,_=tick(z,exit['receipt'])
    ok(q[0]<z[0])
    out.update(bid=z[1],bid_ms=z[0],duration_ms=z[0]-q[0])
    for cost,hair,fee in COSTS:
        qty=full*F(hair,1000)
        out['net'][cost]=math.floor(qty*bid*F(hair,1000)*D)-TICKET-2*fee if qty<=depth else None
    out.update(price='priced'if all(n is not None for n in out['net'].values())else 'exit depth')
    return out
def score(info,prefix):
    windows=[]
    for i,key in enumerate(('a','b')):
        if key not in info:continue
        signal=info[key]
        start,finish=str(i),str(i+2)
        ent=info.get(start);ex=info.get(finish)
        if ent:ok(signal['done']<s.OFFSETS[start][0])
        picks=signal['picks']
        syms=sorted(set(y for x in picks.values()for y in x if y))
        prices={k:quote(k,ent,ex)for k in sorted(set(syms)|{'SOLUSDT','SOLUSDC'})}
        if not ent or not ex:
            for row in prices.values():
                if row['price'].startswith('waiting'):
                    if not ent and len(prefix)>SEQ.index(start):row['price']='opening window missed'
                    elif len(prefix)>SEQ.index(finish):row['price']='closing window missed'
        rows=[]
        for basket,choices in picks.items():
            ref='SOLUSDT' if basket=='majors'else 'SOLUSDC'
            base=prices[ref]['net'].get('standard')
            for j,sym in enumerate(choices,1):
                net=prices[sym]['net'].get('standard')if sym else 0
                active=prices[sym]['capacity']if sym else 'cash'
                rows.append(dict(basket=basket,id=j,chosen=sym,capacity=active,
                              net=net,vs_sol=net-base if net is not None and base is not None else None))
        ok(len(rows)==24)
        windows.append(dict(start=key,asof=signal['asof'],available=signal['priced'],choices=rows,
                   picks=syms,prices=prices,mood=signal['mood'],missing=signal['notes']))
    return dict(study=PIN,raw=dict(zip(SEQ,prefix)),unit='USD millionths',windows=windows,
               orders=0,eligible_pilot_count=0,closed_for_promotion=0,distinct_selection_windows=sum(len(x['picks'])for x in windows))
def run(prefix):
    record=score(load(prefix),prefix)
    h=write(HERE/('comparison-'+str(len(prefix))+'.json'),canon(record))
    print('projection',len(prefix),h)
    for case in record['windows']:
        print(case['start'],len(case['available']),'active histories')
        for sym in case['picks']:
            q=case['prices'][sym]
            print(sym,q['capacity'],q['minimum'],q['price'],q['net'])
if __name__=='__main__':run(sys.argv[1:])
