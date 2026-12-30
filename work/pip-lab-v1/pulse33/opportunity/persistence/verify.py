"""Five immutable quote screens. Standard library, no further market observations."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import re

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]/"operator"/"paper"
FILES=(
    ("Selection.json","299545453c6ecaeaf7c8c16792bfabc91c87d2e9851aa9afd9c37ffd67b324c7"),
    ("contrast/Result.json","3b0f5cfe0e5a14433853d3596e07f974aa40fcb23a83197bc18a249ab988a910"),
    ("Result.json","3c1339533eeea2fb0ff126e3afd314654cc0f82a2097b58e823db40b26b7141a"),
    ("ManualCheck.json","cbee4aa0847a1a49dc8d6f84649e97a3265c722c963e61f3b656bd0fbcbd40e6"),
    ("FinalRead.json","293144710c428ccae65b8cd09af2e635b2120497df51f39bc043be138ba3041e"))
CORE=set("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
REVIEW={"SPY","TEVA","VNQ"}


def ns(s):
    m=re.fullmatch(r"2026-12-30T([01]\d|2[0-3]):([0-5]\d):([0-5]\d)(?:\.(\d{1,9}))?Z",s)
    assert m
    h,minute,second,mapart=m.groups()
    return ((int(h)*60+int(minute))*60+int(second))*10**9+int((mapart or "").ljust(9,"0"))


def exact(row,t):
    source=row.get("source_utc") or row["quoted_utc"]
    age=ns(t)-ns(source)
    if "age_ns" in row:
        assert row["age_ns"]==age
    else:
        assert row["age_ms"]==age//10**6
    b,a=F(row["bid"]),F(row["ask"])
    return 0<=age<=5*10**9 and 0<b<a and 20000*(a-b)<=25*(a+b)


def get_screens():
    out=[]
    for i,(name,digest) in enumerate(FILES):
        raw=(ROOT/name).read_bytes()
        assert sha256(raw).hexdigest()==digest
        x=json.loads(raw)
        assert x["orders"]==0 and x["research_only"] is True
        if i==0:
            t=x["seen"]
            assert x["received"]==x["requested"]==len(x["rows"])==21
            assert {r["symbol"] for r in x["rows"]}==CORE|REVIEW
            assert {r["symbol"] for r in x["rows"] if r["reason"]=="instrument under review"}==REVIEW
            keep=set(x["passed"])
            assert len(keep)==len(x["passed"])==x["counts"]["passes screen"]
            assert keep=={r["symbol"] for r in x["rows"] if r["accepted"] is True}
            assert keep=={r["symbol"] for r in x["rows"] if r.get("ask") is not None and exact(r,t)}
        elif i==1:
            t=x["asof"]
            assert x["market"]=="IEX" and set(x["under_review"])==REVIEW
            regular=[r for r in x["rows"] if r["group"]=="regular"]
            assert len(regular)==18 and {r["symbol"] for r in regular}==CORE
            keep={r["symbol"] for r in regular if r["usable"] is True}
            assert keep=={r["symbol"] for r in regular if r["reason"]=="pass"}
            assert keep=={r["symbol"] for r in regular if exact(r,t)}
            assert len(keep)==x["groups"]["regular"]["passed"]
        elif i==2:
            t=x["exit"]
            assert x["selection_sha256"]==FILES[0][1] and x["entry"]==out[0][0]
            assert ns(t)-ns(x["entry"])==x["duration_ns"]
            keep=set(x["exit_passed"])
            assert len(keep)==len(x["exit_passed"])==x["exit_counts"]["passes screen"]
            assert sum(x["exit_counts"].values())==21 and x["exit_counts"]["instrument under review"]==3
        else:
            d=x["observed"]
            t=d["seen_utc"]
            assert d["open"] is True and d["feed"]=="IEX" and d["orders"]==0
            assert d["requested"]==d["received"]==len(d["rows"])==21
            assert {r["symbol"] for r in d["rows"]}==CORE|REVIEW
            assert {r["symbol"] for r in d["rows"] if r["status"]=="instrument under review"}==REVIEW
            keep={r["symbol"] for r in d["rows"] if r["status"]=="research price"}
            assert len(keep)==d["research_prices"]
            assert keep=={r["symbol"] for r in d["rows"]
                          if r.get("ask") is not None and r.get("bid") is not None and exact(r,t)}
        assert keep<=CORE and (not out or ns(t)>ns(out[-1][0]))
        out.append((t,keep))
    return out


def roll(screens,group):
    ids=lambda names:{group(s) for s in names}
    pop=ids(CORE)
    sets=[ids(s) for t,s in screens]
    changes=[dict(lost=sorted(a-b),gained=sorted(b-a),retained=len(a&b),
                  neither=len(pop-(a|b))) for a,b in zip(sets,sets[1:])]
    return dict(population=len(pop),passing=[len(s) for s in sets],
                positives=sum(map(len,sets)),all_five=sorted(set.intersection(*sets)),
                any=sorted(set.union(*sets)),changes=changes)


def alternate(screens):
    # Independent per-name bit strings, then OR the two Alphabet paths before counting.
    m={s:"".join("1" if s in passed else "0" for _,passed in screens) for s in CORE}
    assert m["GOOG"]=="00111" and m["GOOGL"]=="11111" and m["MSFT"]=="10010"
    assert Counter(m.values())=={"00000":12,"11111":4,"10010":1,"00111":1}
    merged=m.copy()
    merged["Alphabet"]=format(int(merged.pop("GOOG"),2)|int(merged.pop("GOOGL"),2),"05b")
    for paths,fn in ((m,lambda s:s),(merged,lambda s:"Alphabet" if s in {"GOOG","GOOGL"} else s)):
        summary=roll(screens,fn)
        assert summary["population"]==len(paths)
        assert summary["all_five"]==sorted(k for k,v in paths.items() if "0" not in v)
        assert summary["any"]==sorted(k for k,v in paths.items() if "1" in v)
        assert summary["passing"]==[sum(int(p[i]) for p in paths.values()) for i in range(5)]
        for i,change in enumerate(summary["changes"]):
            states=Counter(p[i:i+2] for p in paths.values())
            assert (len(change["lost"]),len(change["gained"]),change["retained"],change["neither"])==tuple(
                states[k] for k in ("10","01","11","00"))
    return {k:v for k,v in sorted(m.items()) if "1" in v}


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    screens=get_screens()
    listing=roll(screens,lambda x:x)
    issuer=roll(screens,lambda s:"Alphabet" if s in {"GOOG","GOOGL"} else s)
    assert listing["passing"]==[5,4,5,6,5] and listing["positives"]==25
    assert issuer["passing"]==[5,4,4,5,4] and issuer["positives"]==22
    return dict(research_only=True,orders=0,
                observations=[{"utc":t,"symbols":sorted(s)} for t,s in screens],
                listings=listing,issuers=issuer,listing_paths=alternate(screens))


if __name__=="__main__":
    print(json.dumps(run(),sort_keys=True))
