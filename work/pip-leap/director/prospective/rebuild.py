"""Independent frozen-reference compatibility layer. No study application imports."""
from dataclasses import dataclass
from datetime import datetime,timezone
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import gzip,io,json,math

T0=int(datetime(2026,12,26,21,tzinfo=timezone.utc).timestamp())
TEAMS='majors networks scaling defi ai infrastructure gaming payments memes'.split()
ROLES='MARKET_RISK LIQUIDITY_DATA TURNOVER ACTIVITY DIRECTION RANGE_POSITION VWAP OVEREXTENSION BEST_BID BEST_ASK CHANGE_5M CHANGE_15M'.split()
ARMS='10vs9 10vs9Nearest 11vs9 12vs9 rank multiRank random clearedMean cash score10 score11 score12'.split()
FILES={'sample.py','compare.py','Design.md','test_compare.py','statistics_check.py'}
MAX=12*1024*1024
def demand(cond,why):
    if not cond:raise ValueError(why)
def num(x):
    return type(x) in (int,float) and abs(x)<1e31 and math.isfinite(x)
def q(x):
    demand(num(x),'numeric type')
    return F(str(x))
def cut(i):
    demand(type(i)==int and 0<=i<60,'slot')
    return T0+1200*i
def strict_pairs(pairs):
    result={}
    for k,v in pairs:
        demand(k not in result,'duplicate json property')
        result[k]=v
    return result
def bad(x):raise ValueError('non-finite number')
def parse(raw):
    return json.loads(raw,object_pairs_hook=strict_pairs,parse_constant=bad)
def digest(raw):return sha256(raw).hexdigest()
def canonical(packet):
    return json.dumps(packet,separators=(',',':'),sort_keys=True,ensure_ascii=True,allow_nan=False).encode()
def unpack(raw):
    demand(len(raw)<=MAX,'compressed size')
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:content=f.read(MAX+1)
    demand(len(content)<=MAX,'decoded size')
    return parse(content)
def local(p):
    demand(p.is_absolute() and p.resolve()==p and p.is_file() and p.stat().st_size<=MAX,'wrong local file')
    return p.read_bytes()
def seal(root):
    raw=local(root/'seal.json')
    obj=parse(raw)
    demand(obj['origin']==T0 and obj['slots']==60 and obj['locked']<T0-20,'invalid seal time')
    demand(set(obj['files'])==FILES,'scope of study seal')
    for k,v in obj['files'].items():demand(digest(local(root/k))==v,'modified sealed file')
    return digest(raw)

def envelope(record,i,phase,fingerprint):
    t=cut(i)
    demand(phase in ('before','later'),'phase')
    demand(type(record['number'])==int and (record['number'],record['stage'],record['cutoff'],record['seal'])==(i,phase,t,fingerprint),'packet identity')
    if record['state']=='missing':
        demand('cause' in record and 'packet' not in record,'invalid missing entry')
        return None
    demand(record['state']=='ready','unknown state')
    a,b,c=(q(record[x]) for x in ('started','sent','received'))
    lo,hi=(t-20,t) if phase=='before' else (t+900,t+1080)
    demand(lo<=a<=b<=c<=hi,'packet clock')
    p=record['packet']
    demand(record['checksum']==digest(canonical(p)),'packet checksum')
    demand(p['research'] is True and p['trading'] is False and p['saved'] is True and p['state']=='ready','header')
    demand(type(p['cycle'])==int and p['cycle']>0 and p['fresh_for']==120 and 0<=c-q(p['as_of'])<=120,'freshness')
    groups={r['key']:r for r in p['teams']}
    demand(set(groups)==set(TEAMS+['stable','other']) and len(p['teams'])==len(groups),'team roster')
    demand(type(p['coins'])==int and 1<=p['coins']<=2400 and p['coins']==sum(len(x['rows']) for x in groups.values()),'coin count')
    return groups,q(p['as_of']),c,p['cycle']
@dataclass(frozen=True)
class Book:
    team:str
    ticker:str
    base:str
    quote:str
    bid:F
    ask:F
    stamp:F
    volume:F
    minimum:F|None
    yes:int|None
    @property
    def key(self):
        return self.team,self.ticker,self.base,self.quote
def votes(row):
    panel=row['votes']
    demand(isinstance(panel,list) and len(panel)==12,'panel length')
    ids=[item['agent'] for item in panel]
    demand(sorted(ids)==sorted(ROLES),'voter identities')
    choices={item['agent']:item['vote'] for item in panel}
    demand(set(choices.values())<={'YES','NO','WAIT'},'invalid vote')
    yes=sum(x=='YES' for x in choices.values())
    waiting=sum(x=='WAIT' for x in choices.values())
    demand(type(row['yes'])==type(row['waiting'])==int and (yes,waiting)==(row['yes'],row['waiting']),'tally')
    demand(type(row['vetoes'])==list,'veto list')
    complete=not waiting and not row['vetoes'] and all(choices[r]=='YES' for r in ROLES[:2])
    demand(row['passed'] is (complete and yes>=10),'flag')
    return yes if complete else None

def group_rows(env,i,team,entry):
    if env is None:return [],'no_packet'
    groups,stamp,rec,cycle=env
    t=cut(i)
    g=groups[team]
    try:
        demand(not g['faults'] and not g.get('error') and g['rounds']==cycle,'team issue')
        demand(type(g['rows'])==list and type(g['count'])==int and g['count']==len(g['rows']),'team count')
        usable=[]
        bases=set()
        for r in g['rows']:
            b,c=r['base'],r['quote']
            demand(r['team']==team and c in ('USDT','USDC') and b!=c and b.isalnum() and 1<=len(b)<=32,'identity')
            demand(r['symbol']==b+c and b not in bases,'duplicate or incorrect identity')
            bases.add(b)
            low,high,v=q(r['bid']),q(r['ask']),q(r['volume'])
            floor=q(r['min_order']) if r['min_order'] is not None else None
            demand(0<low<high and v>0 and (floor is None or floor>0),'price or minimum')
            when,expiration=q(r['at']),q(r['valid_until'])
            demand(0<=expiration-when<=F('120.00001'),'expiry span')
            at=t if entry else rec
            if not when<=stamp<=rec or not when<=at<=expiration or at-when>120:continue
            if not entry and not t+900<=when<=t+1080:continue
            yes=votes(r) if entry else None
            if entry and yes is None:continue
            usable.append(Book(team,b+c,b,c,low,high,when,v,floor,yes))
        return usable,None
    except (KeyError,TypeError,AttributeError,ValueError,OverflowError) as e:
        return [],'invalid: '+str(e)

@dataclass(frozen=True)
class Pick:
    arm:str
    target:Book
    controls:tuple|None

def ranking(x):return -x.yes,-x.volume,x.ticker
def choose(i,team,available):
    ordered=sorted(available,key=ranking)
    winners=[x for x in ordered if x.yes>=10]
    result=[]
    for score in range(10,13):
        if not any(x.yes==score for x in winners):continue
        a=next(x for x in winners if x.yes==score)
        peers=[x for x in ordered if x.yes==9 and x.quote==a.quote]
        result.append(Pick(f'score{score}',a,()))
        result.append(Pick(f'{score}vs9',a,(peers[0],) if peers else None))
        if score==10:
            distance=lambda b:(max(a.volume,b.volume)/min(a.volume,b.volume),b.ticker)
            result.append(Pick('10vs9Nearest',a,(min(peers,key=distance),) if peers else None))
    if winners:
        main=winners[0]
        family=tuple(x for x in ordered if x.quote==main.quote)
        passing=tuple(x for x in family if x.yes>=10)
        key='.'.join(['Pip-D26-three-colors-70931',str(i),team,main.quote]).encode('utf-8')
        slot=int.from_bytes(sha256(key).digest(),'big')%len(family)
        control=sorted(family,key=lambda x:x.ticker)[slot]
        result.extend([Pick('rank',main,passing),Pick('cash',main,()),Pick('random',main,(control,)),Pick('clearedMean',main,family)])
        if len(passing)>1:result.append(Pick('multiRank',main,passing))
    return tuple(result)
def leg(entry,exit):
    a=entry
    if exit is None:return None
    demand(a.key==exit.key and a.stamp<exit.stamp,'bad mark key/time')
    ratio=exit.bid/a.ask
    drift=100*(exit.bid/a.bid-1)
    spread=100*exit.bid*(a.ask-a.bid)/(a.bid*a.ask)
    gross=100*(ratio-1)
    fee=F(1,5)*ratio
    net=100*(ratio*F(998,1000)-1)
    stress=100*(ratio*F(995,1000)-1)
    assert net==drift-spread-fee and gross==drift-spread
    return dict(net=net,gross=gross,drift=drift,stress=stress,spread=spread,fee=fee)
def cell(p,i,marks,prices):
    x=p.target
    ys=p.controls
    left=prices[x.key]
    missing=[] if ys is None else [a.ticker for a in ys if prices[a.key] is None]
    if ys is None:status='no_peer'
    elif missing:status='missing_peer' if left is not None else 'missing_both'
    else:status='priced' if left is not None else 'missing_leader'
    def cap(v):return 'unknown' if x.minimum is None else 'possible' if x.minimum<=v else 'too_high'
    row=dict(slot=i,category=x.team,comparison=p.arm,asset=x.ticker,base=x.base,yes=x.yes,quote=x.quote,
             at=float(x.stamp),ask=float(x.ask),bid=float(x.bid),volume=float(x.volume),
             minimum=float(x.minimum) if x.minimum else None,
             later_at=float(marks[x.key].stamp) if x.key in marks else None,
             later_bid=float(marks[x.key].bid) if x.key in marks else None,
             entry_gate=cap(F(82,100)),resale_gate=cap(F(695606,1000000)),
             peers=' '.join(y.ticker for y in ys or ()),count=len(ys or ()),
             self_draw=p.arm=='random' and x.key==ys[0].key,status=status,absent_peers=' '.join(missing))
    def shown(v):return None if v is None else round(float(v),12)
    for field in ('net','gross','stress','drift','spread','fee'):
        lval=left[field] if left else None
        if ys is None or missing:rval=None
        elif not ys:rval=F(0)
        else:rval=sum(prices[y.key][field] for y in ys)/len(ys)
        row[field]=shown(lval-rval) if status=='priced' else None
        if field=='net':
            row['focal_net']=shown(lval)
            row['reference_net']=shown(rval)
    return row

def inspect_slot(i,old,next_packet,seal_id):
    before=envelope(old,i,'before',seal_id)
    frozen={}
    for key in TEAMS:
        book,err=group_rows(before,i,key,True)
        frozen[key]=(tuple(book),choose(i,key,book),err)
    # First access to follow-up is after all nine slates are frozen.
    after=envelope(next_packet(),i,'later',seal_id)
    ledger=[]
    trace=[]
    legs=[]
    for team,(entries,tickets,err) in frozen.items():
        follow,bad_packet=group_rows(after,i,team,False)
        marks={x.key:x for x in follow}
        prices={x.key:leg(x,marks.get(x.key)) for x in entries}
        trace.append(dict(slot=i,team=team,cleared=len(entries),passing=sum(x.yes>=10 for x in entries),
                          nines=sum(x.yes==9 for x in entries),marks=len(marks),
                          entry_error=err,exit_error=bad_packet))
        ledger.extend(cell(p,i,marks,prices) for p in tickets)
        for x in entries:
            m=marks.get(x.key)
            legs.append(dict(slot=i,team=team,symbol=x.ticker,ask=float(x.ask),bid=float(x.bid),at=float(x.stamp),
                             later_bid=float(m.bid) if m else None,later_at=float(m.stamp) if m else None,
                             yes=x.yes,quote=x.quote,min_order=float(x.minimum) if x.minimum else None,
                             components={k:round(float(v),12) for k,v in prices[x.key].items()} if m else None))
    return ledger,trace,legs
