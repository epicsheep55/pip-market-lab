"""Independent invented visit chronology, with out-of-window and stale controls."""
import sys
from pathlib import Path
import hashlib
import json
from copy import deepcopy
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from independent import sequence as s

def check(ok):
    if not ok:
        raise RuntimeError("unexpected synthetic state")

def make(slot):
    a=s.stamp(slot)
    p=[dict(start=j*100, count=100, total=5000, next=(j+1)*100, sent=a+j*1500,
            received=a+j*1500+300, hash="a"*64, bytes=48000, sync=a) for j in range(20)]
    rr=[dict(page=i//100, id=str(i+1), rank=i+1,symbol="A"+str(i),slug="a"+str(i),active=True,
             price="10", cap="100000000", volume="10000000", h="3",d="1",w="2") for i in range(2000)]
    return dict(slot=slot,begin=a,finish=a+29000,attempted=20,pages=p,rows=rr,screen=s.screen(rr),status="complete",halted=None)

def main():
    base=make("0010")
    receipts=dict(slots=["0010","0110","0210"],visits=[base,None,make("0210")],halted=None)
    check(s.review(receipts)==(True,False,True))
    new=deepcopy(base)
    new.update(status="unknown",screen=s.screen(new["rows"],False))
    old=new["pages"][0]
    old["sync"]=new["finish"]-600001
    check(not s.audit_visit("0010",new))
    old["sync"]=None
    check(not s.audit_visit("0010",new))
    old["sync"]=old["received"]+30001
    check(not s.audit_visit("0010",new))
    first=base["pages"][0]
    first["sync"]=base["finish"]-600000
    check(s.audit_visit("0010",base))
    first["sync"]=first["received"]+30000
    check(s.audit_visit("0010",base))
    bad=0
    def reject(info):
        nonlocal bad
        try:s.review(info)
        except ValueError:
            bad+=1
        else:raise RuntimeError("accepted inconsistent visit")
    for key,value in [("next",None),("count",101),("count",99),("start",False),("total",1),
                      ("hash","a"),("bytes",0),("bytes",524289),("received",first["sent"]+8100),
                      ("sent",first["sent"]-1),("received",first["sent"]+1501),("sync",None),
                      ("sync",base["finish"]-600001),("sync",first["received"]+30001)]:
        f=deepcopy(receipts)
        f["visits"][0]["pages"][0][key]=value
        reject(f)
    for key,value in [("status","unknown"),("attempted",19),("rows",base["rows"][:-1]),("screen",{}),
                      ("slot","0011"), ("finish",base["begin"]+58001)]:
        f=deepcopy(receipts)
        f["visits"][0][key]=value
        reject(f)
    alt=make("0110")
    f=deepcopy(receipts)
    f["slots"][1]="0109"
    reject(f)
    f=deepcopy(receipts)
    stalled=dict(slot="0110",attempted=1,halted="http_429",begin=alt["begin"],finish=alt["begin"]+135,
                 pages=[],rows=[],screen=s.screen([],False),status="unknown")
    f.update(halted="http_429",visits=[base,stalled,None])
    check(s.review(f)==(True,False,False))
    f["visits"][-1]=receipts["visits"][-1]
    reject(f)
    f.update(halted="claim_without_receipt",visits=[base,None,None])
    check(s.review(f)==(True,False,False))
    f["visits"][-1]=receipts["visits"][-1]
    reject(f)
    return {"accepted":8,"rejected":bad,"synthetic_only":True,"network_calls":0}

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
if __name__=="__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise ValueError("isolated Python 3.12")
    result=main()
    result["hashes"]={f:digest(HERE/f) for f in ("sequence.py","order_check.py","rules.py","Agreement.json")}
    b=(json.dumps(result,sort_keys=True,separators=(",",":"))+"\n").encode("ascii")
    out=HERE/"Chronology.json"
    if sys.argv[1:]==["seal"]:
        with out.open("xb") as h:h.write(b)
    elif sys.argv[1:]!=["check"]:
        raise ValueError("seal or check")
    check(b==out.read_bytes())
    print(result["accepted"],result["rejected"],digest(out))
