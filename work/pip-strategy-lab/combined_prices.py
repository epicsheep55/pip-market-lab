"""Single manual price archive. Add labels for separate simulated markets only."""
from __future__ import annotations
import sys,time
from pathlib import Path
from contextlib import contextmanager
from records import ROOT,load,addr,utc,LIVE
from strategy import SPLITS
from stream_records import events
import delayed
from reference_evidence import capture,LEDGER

def window_rows(tag,stream,cut):
    if tag.startswith('fixed') or tag.endswith('-design'):return []
    purpose,n=tag.split('-')
    start,end=SPLITS[int(n)-1:int(n)+1]
    rows=[]
    for x in stream.tickets.values():
        r=x["row"]
        if not start<=r["at"]<end or not x["selected"]:continue
        if purpose=="primary":rows.append(r)
        if purpose=="extended"and r["at"]+240*60>end+65*60:rows.append(r)
        if purpose=="partial"and r["at"]+240*60<cut:rows.append(r)
    return rows

class Quiet:
    """Only read the public experiment record since the last check."""
    def __init__(self,path):
        self.path=path
        self.pos=0
        self.latest=0
        self.due={}
    def update(self,p):
        kind=p["kind"]
        if kind=="candle"and p["status"]not in ("live provider limit","busy","pacing"):
            self.latest=p["saved"]
            if p["status"]=="HTTP 429":self.latest+=1800
            if p["status"]in ("HTTP 401","HTTP 403","HTTP 418","HTTP 451"):self.latest=SPLITS[-1]+5400
        if kind=='ticket'and p["watch"]:
            for h in ([15,60]if self.path.name in ("eight.jsonl","continuity.jsonl")else[5,15,30,60]):self.due[p['cycle'],p['mint'],h]=p["pair"]["buy"]["sent"]+h*60
        if kind=="resale":self.due.pop((p["cycle"],p["mint"],p["horizon"]),None)
    def clear(self):
        import json
        if not self.path.is_file():return True
        with self.path.open("rb")as src:
            if src.seek(0,2)<self.pos:raise ValueError("journal shortened")
            src.seek(self.pos)
            while True:
                line=src.readline()
                if not line.endswith(b"\n"):break
                self.update(json.loads(line))
                self.pos=src.tell()
        now=time.time()
        return now-self.latest>=33 and not any(-30<=now-t<=66 for t in self.due.values())

@contextmanager
def additional(labs):
    original=delayed.groups
    clear=delayed.secondary_clear
    clocks=[Quiet(path)for path,f in labs]
    def groups(tag,obs):
        if tag in {f"replay-{n}"for n in range(1,5)}:
            from cash_forecast import needs_capture
            n=int(tag[-1])
            fresh,cut,out=needs_capture(n,obs)
            if (ROOT/"eight.jsonl").is_file():
                from eight_replay import additional_labels
                fresh+=additional_labels(n,fresh,time.time())
            if (ROOT/"continuity.jsonl").is_file():
                from continuity_read import capture as recovered
                from cash_forecast import histories,market_key
                existing={market_key(r)for r in fresh}
                current=histories()
                stamp=time.time()
                for t in recovered(stamp).tickets.values():
                    r=t["row"]
                    if not SPLITS[n-1]<=r["at"]<SPLITS[n]:continue
                    key=market_key(r)
                    if key in existing:continue
                    last=int(r["at"]//300)*300
                    if any(last<=ts<=stamp and last-300 in data for ts,data,proof in current.get(key,[])):continue
                    existing.add(key)
                    fresh.append(r)
            return fresh,cut,out
        items,cut,out=original(tag,obs)
        if not (tag.startswith('fixed') or tag.endswith('-design')):
            for path,f in labs:
                if path.is_file():items=items+window_rows(tag,f(),cut)
        return items,cut,out
    def quiet():
        return clear() and all(z.clear() for z in clocks)
    try:
        delayed.groups=groups
        delayed.secondary_clear=quiet
        yield
    finally:
        delayed.groups=original
        delayed.secondary_clear=clear

def run(tag,step,cap):
    if tag.startswith("replay-")and step!=5:raise ValueError("5m replay bars only")
    labs=[(LEDGER,capture)]
    if (ROOT/"smaller.jsonl").is_file():
        from smaller_evidence import capture as other_capture,LEDGER as other
        labs.append((other,other_capture))
    if (ROOT/"eight.jsonl").is_file():
        from eight_read import capture as capture_eight,LEDGER as eight_path
        labs.append((eight_path,capture_eight))
    if (ROOT/"continuity.jsonl").is_file():
        from continuity_read import capture as recovered,JOURNAL as c_path
        labs.append((c_path,recovered))
    with additional(labs):
        delayed.fetch(tag,step,cap)

if __name__=="__main__":
    run(sys.argv[1],int(sys.argv[2]),int(sys.argv[3]))
