"""Deliberately invented records to test captions. No sample files or real clock reads."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import runpy

RULE=Path(__file__).resolve().parents[3]/"evidence50/field/second.py"


def fixture(empty=False):
    assert sha256(RULE.read_bytes()).hexdigest()=="122e9a2582f5bfbbe4df505e6b0c2a7ea1fcbf6ddee7b5e40557caeb270262fa"
    reader=runpy.run_path(RULE)
    start=1_800_000_000_000_000
    cycles=[]
    for index,arm in enumerate("ABBABAABABBA",1):
        screen=start+(index-1)*60_000_000
        rows=[]
        def add(coin,amount=500000,event=None,**changes):
            attempt=None
            if event:
                attempt=dict(method="order" if arm=="A" else "build",bps=74 if arm=="A" else 75,
                             amount=amount,event=event,reason="buy_approved" if event=="entry_refused" else "example")
                if event=="pair":
                    attempt.update(begin_us=screen,buy_us=screen+1_000_000,sale_us=screen+4_000_000,
                                   finish_us=screen+5_000_000,batch_us=5_000_000,pair_us=4_000_000,
                                   exact_lot=True,checks_ok=True,minimum=amount+1,fresh_now=index!=1)
            rows.append(dict(slot=len(rows)+1,coin=coin,pool=100*index+len(rows)+1,amount=amount,
                             selected=True,preflight=True,started=False,attempt=attempt)|changes)
        if not empty:
            if index==1:
                add(1,event="pair");add(2);add(3,750000,preflight=False)
            elif index==2:
                add(4,event="entry_refused");add(3,820000)
            elif index==4:
                add(5,510000,"timeout")
            elif index==5:
                add(6,820000,"invalid")
            elif index==6:
                add(7,1000000,"pair")
            elif index==7:
                add(8,event="entry_refused")
                rows[-1]["attempt"].update(method="build",bps=75)
            elif index==8:
                add(9,750000,"expired");add(10,preflight=None);add(11,started=True)
            elif index==9:
                add(12,event="pair");add(None);add(13)
            elif index==10:
                rows=None
            elif index==12:
                add(14)
        cycles.append(dict(position=index,screen_us=screen if rows is not None else None,
                           review_us=screen+10_000_000 if rows is not None else None,rows=rows))
    generated=dict(start_us=start,until_us=start+1_800_000_000,cycles=cycles)
    raw=reader["canonical"](generated)
    value=reader["calculate"](raw)
    blocks=value["rounds"]
    groups=[g for block in blocks for g in block["groups"]]
    if empty:
        assert value["assigned"]==0 and len(groups)==6 and all(g["availability"] is None for g in groups)
    else:
        counts=Counter(d["status"] for group in groups for d in group["decisions"])
        assert counts==dict(success=3,failure=3,late=2,missing=1) and value["assigned"]==9
        assert sum(g["still_fresh"] for g in groups)==2
        assert value["breaches"]==[dict(position=7,slot=1,reason="substitution")]
        assert value["unresolved_positions"]==[9,10,11,12]
        assert blocks[0]["groups"][0]["availability"]==[1,2] and blocks[0]["groups"][0]["still_fresh"]==0
        assert blocks[0]["groups"][1]["availability"]==[0,1]
        assert blocks[2]["positions"][0]["rows"]["assigned"]==1
        assert blocks[2]["positions"][1]["missing"] and blocks[2]["positions"][2]["empty"]
    return raw,reader["canonical"](value)


if __name__=="__main__":
    for state in (False,True):
        import json
        data=json.loads(fixture(state)[1])
        print("Synthetic assignments",data["assigned"],"unresolved positions",data["unresolved_positions"])
