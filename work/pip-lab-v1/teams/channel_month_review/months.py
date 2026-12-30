"""PIP-116. Reconcile two PIP-115 comparison dictionaries, then compare exit months."""
from bisect import bisect_right
from datetime import datetime, UTC
from hashlib import sha256
import json
from random import Random


def utc(y,m):
    return int(datetime(y,m,1,tzinfo=UTC).timestamp())


BOUNDARIES=tuple(utc(2024+k//12,k%12+1) for k in range(3,36))
BEGIN,MID,END=BOUNDARIES[0],BOUNDARIES[16],BOUNDARIES[-1]
PERIODS={"full":(BEGIN,END),"early":(BEGIN,MID),"late":(MID,END)}
HOUR=3600
ASSETS=("JUPUSDT","PYTHUSDT","RAYUSDT")
TERMS={"standard":(50,21000,True),"ceiling":(50,50000,True),"stress":(150,50000,True),
       "existing":(50,21000,False),"free":(0,0,False)}
POLICIES=("channel","hold")
ALL_KEYS={f"{r}|{p}|{c}|{o}" for r in POLICIES for p in PERIODS for c in TERMS for o in ("none",*ASSETS)}
FIELDS=set("cash sales positive stops fees locked blocked unresolved best ledger passive".split())
BANK=8_000_000
TICKET=620_000
STARTS_SHA="9ecf6b8f5cfe76c150f7ee15df91ec43e039626758f3e7d70b655d08a0d7698d"


def require(ok,reason):
    if not ok:
        raise ValueError(reason)


def canonical(obj):
    return json.dumps(obj,sort_keys=True,ensure_ascii=True,separators=(",",":"),allow_nan=False)


def convert(lamports):
    micro,remainder=divmod(lamports*60,1000)
    require(remainder==0,"fractional charge")
    return micro


def integer(x):
    return type(x) is int


def validate_path(key,record):
    """Validate the common typed record. Return only the selected full, no-omission pair."""
    policy,period,cost,omit=key.split("|")
    low,high=PERIODS[period]
    symbols=set(ASSETS)-{omit}
    selected=period=="full" and omit=="none"
    require(type(record) is dict and record.keys()==FIELDS,"record schema")
    unresolved=record["unresolved"]
    require(type(unresolved) is bool and not (selected and unresolved),"selected path unresolved or wrong flag type")
    for field in ("sales","positive","stops","fees","locked","blocked"):
        require(integer(record[field]) and record[field]>=0,"fee or count type")
    require((record["cash"] is None) if unresolved else integer(record["cash"]),"closing cash type")
    require(record["best"] is None or integer(record["best"]),"largest change type")
    passive,rows=record["passive"],record["ledger"]
    require(type(passive) is dict and passive.keys()==symbols and
            all(v is None or integer(v) for v in passive.values()),"passive coverage")
    require(type(rows) is list and len(rows)==record["sales"],"ledger length")
    haircut,lamports,pay_setup=TERMS[cost]
    fee=convert(lamports)
    extra=convert(298*2575) if pay_setup else 0
    unchanged=TICKET*(10000-haircut)**2//100_000_000
    cash=BANK
    used=set()
    last=low-1
    wins=stops=0
    best=None
    changes=[0]*32
    counts=[0]*32
    for row in rows:
        require(type(row) is list and len(row)==8 and all(integer(row[i]) for i in (1,2,3,5,6,7)),
                "typed ledger row")
        name,d,entry,exit_,reason,outlay,receipt,change=row
        require(type(name) is str and name in symbols and type(reason) is str,"name or reason")
        require(last<d and d%(6*HOUR)==0 and entry==d+HOUR and d+97*HOUR<high and
                entry<exit_<high and exit_%HOUR==0,"chronology or occupied decision")
        if policy=="hold":
            require((reason=="hold" and exit_-entry==96*HOUR) or
                    (reason=="stop" and exit_-entry<=96*HOUR),"fixed exit timing")
        else:
            require((reason=="channel" and (exit_-HOUR)%(6*HOUR)==0) or reason=="stop" or
                    (reason=="end" and exit_==high-HOUR),"channel exit timing")
        if reason=="stop":
            require(100*receipt<=85*outlay,"stop above boundary")
            stops+=1
        deposit=extra if name not in used else 0
        require(outlay==TICKET+fee+deposit and outlay<=800000 and 10*outlay<=cash and
                100*(unchanged-2*fee)>=95*TICKET and min(97*TICKET,100*unchanged)-100*fee>85*outlay,
                "entry cost, fee convention or funding")
        require(receipt>=-fee and receipt-outlay==change,"net closing proceeds minus entry outlay")
        used.add(name)
        last=exit_
        wins+=int(change>0)
        best=change if best is None else max(best,change)
        cash+=change
        month=bisect_right(BOUNDARIES,exit_)-1
        changes[month]+=change
        counts[month]+=1
    require(record["stops"]==stops and record["positive"]==wins and
            record["best"]==best,"stop, profitable or best trade")
    require(sum(counts)==len(rows) and BANK+sum(changes)==cash,"calendar reconciliation")
    if not unresolved:
        require(cash==record["cash"] and len(rows)*2*fee==record["fees"] and
                len(used)*extra==record["locked"],"cash, network charges or deposits")
    return (changes,counts) if selected else None


def validated(left,right):
    """No resampling or score until two complete typed dictionaries have passed."""
    for src in (left,right):
        require(type(src) is dict and src.keys()==ALL_KEYS,"120 required paths")
    # JSON type identity distinguishes booleans, null, integers and strings.
    require(canonical(left)==canonical(right),"two source dictionaries disagree")
    included={}
    for key in sorted(ALL_KEYS):
        try:
            selected=validate_path(key,left[key])
        except ValueError as err:
            raise ValueError(key+" "+str(err)) from None
        if selected is not None:
            rule,_,cost,_=key.split("|")
            included[cost,rule]=selected
    require(len(included)==10,"selected matrix")
    return included


def start_bytes():
    stream=Random(19)
    buf=bytes(stream.randrange(32) for _ in range(80_000))
    require(sha256(buf).hexdigest()==STARTS_SHA,"sample stream mismatch")
    return buf


def blocks(values):
    require(len(values)==32 and all(integer(v) for v in values),"32 signed whole-microdollar months")
    ring=values+values[:3]
    return [sum(ring[k:k+4]) for k in range(32)]


def ranks(sample):
    ordered=sorted(sample)
    return [ordered[r] for r in (499,4999,9499)]


def case(channel,hold,starts):
    ledger_a,count_a=channel
    ledger_b,count_b=hold
    a,b=blocks(ledger_a),blocks(ledger_b)
    ta,tb=sum(ledger_a),sum(ledger_b)
    windows=sum(a[i]>max(0,b[i]) for i in range(29))
    delete_block=sum(ta-a[i]>max(0,tb-b[i]) for i in range(0,32,4))
    x,y=[],[]
    for j in range(0,len(starts),8):
        group=starts[j:j+8]
        x.append(sum(map(a.__getitem__,group)))
        y.append(sum(map(b.__getitem__,group)))
    require(len(x)==len(y)==10_000,"repetition count")
    delta=[u-v for u,v in zip(x,y,strict=True)]
    return dict(channel=ledger_a,hold=ledger_b,channel_count=count_a,hold_count=count_b,
                positive=sum(u>0 for u in x),wins=sum(d>0 for d in delta),
                both=sum(u>0 and d>0 for u,d in zip(x,delta,strict=True)),
                hold_positive=sum(v>0 for v in y),ties=delta.count(0),
                windows=windows,delete_block=delete_block,
                quantiles=dict(channel=ranks(x),hold=ranks(y),difference=ranks(delta)))


def comparison(left,right):
    retained=validated(left,right)
    starts=start_bytes()
    return dict(starts_sha256=sha256(starts).hexdigest(),
                cases={cost:case(retained[cost,"channel"],retained[cost,"hold"],starts) for cost in TERMS})

