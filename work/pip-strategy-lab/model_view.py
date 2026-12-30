"""Small, aggregate snapshot of the separate public paper book."""
from __future__ import annotations
from collections import Counter
from records import ROOT,LIVE,load,finite,AGENTS,VETOES,utc
from reference_evidence import capture,OPEN,CLOSE,comparisons,Archive,inactive
from strategy import RULES,INTERVALS

def status(now):
    try:
        desk=load(LIVE/"status.json")
        good=finite(desk["at"]) and -2<=now-desk["at"]<=70
        b=desk['portfolio']
        disconnected=all(b.get(k)is False for k in ("authorized","armed","connected"))
        return dict(at=desk["at"],mode="unknown"if not good else
                    "reference"if disconnected else "active"if b.get("armed")and b.get('authorized')else "other")
    except (OSError,ValueError,KeyError,TypeError,AttributeError):return dict(mode="unknown",at=None)

def digest(obj,now,archive):
    trials=comparisons(obj,archive,dict(comparable=False),now)
    s=obj.summary()
    items=list(obj.features.values())
    scores={k:dict(yes=sum(f['scores'][k]is True for f in items),
                  unknown=sum(f['scores'][k]is None for f in items))for k in sorted({s for v in RULES.values()for s in v})}
    s.update(flagged=sum(bool(v["adverse"])for v in obj.observed.values()),scores=scores,
       references=sum(r['quote_complete']and r['impact_ok']for r in obj.observed.values()),
       both=sum(VETOES<=set(v["yes"])for v in obj.rows.values()),samples=len(items),
       possible=sum(bool(v["eligible"])for v in items),
       pricing=dict(Counter(x["status"]for x in obj.candles.values())))
    return dict(log=s,rules=trials,start=OPEN,end=CLOSE,
                wallet=status(now),note="Independent public simulation only")

def panel(now,archive):
    return digest(capture(now),now,archive)
