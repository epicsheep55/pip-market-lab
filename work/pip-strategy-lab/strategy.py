"""Frozen, one-in-one-out experimental vote table. Isolated from the running desk."""
from __future__ import annotations
from collections import defaultdict
from decimal import Decimal as D
import math
from records import (AGENTS, GATES, SLOTS, VETOES, ROOT, timestamp, utc, finite, public_label, load)
from prices import market_key
from research import day_bridge as db
from research.policy import breadth
from social_signals import evaluate

START=timestamp("2026-12-24T16:30:00")
END=timestamp("2026-12-25T14:30:00")
SPLITS=(START,timestamp("2026-12-24T20:30:00"),timestamp("2026-12-25T02:30:00"),
        timestamp("2026-12-25T08:30:00"),END)
INTERVALS=(5,15,30,60)
PRIMARY='recovery_ownership'
RULES={
    'pip':('x','tg','dev'),
    'breakout':('breakout','tg','dev'),
    'recovery_pair':('recovery','spread','dev'),
    PRIMARY:('recovery','spread','ownership'),
    'breakout_ownership':('breakout','spread','ownership'),
    'pool_continuity':('recovery','resilience','ownership'),
    'organic':('recovery','organic','ownership'),
}
NAMES={"pip":"Pip","breakout":"Breakout only","recovery_pair":"Recovery pair",
       PRIMARY:"Recovery and ownership","breakout_ownership":"Breakout and ownership",
       "pool_continuity":"Pool continuity","organic":"Organic demand"}

def bad(row):
    st=str(row.get('dev_status') or '').lower()
    return (row.get('adverse') is True or 'unresolved project risk' in st or 'still active' in st
            or any(v is not None and (type(v)is not int or v!=0)for v in (row.get("dev_rugs"),row.get("dev_dumps"))))

def number(n,low,high):
    return finite(n)and low<=n<=high

def same_pool(previous,r):
    stamp=r["at"]
    return [v for v in previous if market_key(r)==market_key(v) and 0<stamp-v["at"]<=3600]

def anchor(previous,r,field):
    def fresh(x):
        return number(x.get(field),1,x["at"]) and x["at"]-x[field]<=120
    if not fresh(r):return []
    cur=r[field]
    group={}
    for x in [*same_pool(previous,r),r]:
        if not fresh(x)or not 0<=cur-x[field]<=3600:
            continue
        stamp=x[field]
        def identity(y):
            if field=="audit_at":
                return tuple(y.get(k)for k in ("top10_pct","largest_pct","mint_disabled","freeze_disabled","contract_safe"))
            return y.get("liquidity_usd"),y.get("price")
        if stamp in group and identity(group[stamp])!=identity(x):
            return []
        group[stamp]=x
    if len(group)<3 or cur-min(group)<600:return []
    return [group[k] for k in sorted(group)]

def ownership(previous,r):
    marks=anchor(previous,r,"audit_at")
    if not marks:return None
    for m in marks:
        if bad(m) or any(m.get(k)is False for k in ("mint_disabled","freeze_disabled","contract_safe")):
            return False
        if (any(m.get(k)is not True for k in ("mint_disabled","freeze_disabled","contract_safe"))
                or not number(m.get("top10_pct"),0,100)or not number(m.get("largest_pct"),0,m["top10_pct"])):
            return None
    return (D(str(r["top10_pct"]))-D(str(marks[0]["top10_pct"]))<=D(".5")
        and D(str(r["largest_pct"]))-D(str(marks[0]["largest_pct"]))<=D(".25"))

def resilience(previous,r):
    marks=anchor(previous,r,"observed_at")
    if not marks or not all(number(m.get(k),1e-20,1e16)for m in marks for k in ("price","liquidity_usd")):
        return None
    first=marks[0]
    ratios=[m["liquidity_usd"]/first["liquidity_usd"]*math.sqrt(first["price"]/m["price"]) for m in marks]
    return min(ratios)>=.95

def assemble_fives(raw,at):
    minutes=db.validate_bars(raw or [],60)
    full=[]
    end=int(at//300)*300
    for k in range(1,5):
        t=end-300*k
        chunk=db.block(minutes,t,5,60)
        if not chunk:return {}
        full.append([t,chunk[0]["o"],max(b['h']for b in chunk),min(b['l']for b in chunk),
                     chunk[-1]['c'],sum(b['v']for b in chunk)])
    return db.validate_bars(full[::-1],300)

def technical(row,minute,five=None,*,received_by=None):
    # The feature cutoff is the original scan even when public prices arrive
    # later. In a forward test their actual receipt must precede entry.
    def trusted(packet,step):
        if not packet:return False
        return (packet.get('interval')==step and number(packet.get('fetched_at'),1,10**11)
                and (packet.get('mint'),packet.get('pair'),packet.get('quote'),packet.get('venue'))==market_key(row)
                and (received_by is None or packet['fetched_at']<=received_by))
    if not trusted(minute,1):
        minute=None
    reads=evaluate(row,minute)
    def state(x):
        return {'pass':True,'fail':False,'unknown':None}[x.replay]
    out=dict(recovery=state(reads["DOWNSIDE_RECOVERY"]),spread=state(reads["ACTIVITY_SPREAD"]),breakout=None)
    if minute:
        blocks=assemble_fives(minute['bars'],row["at"])
        if blocks and minute['fetched_at']>=int(row["at"]//300)*300:
            test=db.market_read(blocks,row['at'])
            out["breakout"]=test["setup"]["trigger"]
    return out

def evaluate_rules(row,history,minute=None,organic=None,*,received_by=None,readings=None,flagged=()):
    yes=row["yes"]
    if not isinstance(yes,list)or len(set(yes))!=len(yes) or not set(yes)<=set(AGENTS):
        raise ValueError("Invalid roster")
    retained=set(yes)-SLOTS
    if received_by is not None and not 0<=received_by-row["at"]<=30:
        raise ValueError("Research decision must be fresh")
    prior=same_pool(history,row)
    adverse=row["mint"]in flagged or bad(row)or any(bad(m)for m in prior)
    guards=GATES<=retained and row["route_valid"]is True and not adverse
    organic_value=breadth(organic,row["mint"],row["token_program"],received_by or row["at"])
    scores=dict(x='X_SENTIMENT'in yes,tg='TG_SCANNER'in yes,dev='DEV_WATCHER'in yes,
                ownership=ownership(prior,row),resilience=resilience(prior,row),
                organic={"unknown":None,"pass":True,"fail":False}[organic_value.state])
    if adverse:scores["ownership"]=False
    if readings is None:
        readings=technical(row,minute,received_by=received_by)
    if set(readings)!={"recovery","spread","breakout"}or any(v is not None and type(v)is not bool for v in readings.values()):
        raise ValueError('Unexpected feature')
    scores.update(readings)
    results={}
    for rule,slots in RULES.items():
        count=len(retained)+sum(scores[k]is True for k in slots)
        quorum=count>=10 and VETOES<=retained
        if rule=='pip'and (len(yes)!=count or row["approved"]!=quorum):
            raise ValueError('Recorded votes disagree with control')
        issuer=scores[slots[-1]] is True
        results[rule]=dict(count=count,quorum=quorum,guarded=quorum and guards,
            admission=quorum and guards and issuer)
    return dict(retained=len(retained),scores=scores,guards=guards,adverse=adverse,rules=results)
