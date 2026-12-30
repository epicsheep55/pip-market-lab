"""Independent PIP-336 schedule. Neither test nor seal opens prices. Arithmetic lives in accounts.py."""
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
from pathlib import Path
import csv
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
PLAN="92dce3cc484c2dadc4308678e4507efdf8886ffa15b6cd36b5daec591cf833fa"
IDEAS=HERE.parents[1]
BASE=HERE.parents[2]
PREV=IDEAS/"round27"/"critic"
PRIOR_CODE="1060c08f14494ca7ecffff388eba975942f9a62e32dbee8f3eb86b15e9359bf2"
assert sha256((PREV/"check_v2.py").read_bytes()).hexdigest()==PRIOR_CODE
prior=runpy.run_path(str(PREV/"check_v2.py"))
lib=prior["lib"]
START,END,FIRST,NAMES,FEEDS,TABLES=(lib[k] for k in ("START","END","FIRST","NAMES","FEEDS","TABLES"))
fmt,iso,verified,Withheld=(lib[k] for k in ("money","iso","verified","Withheld"))
SCHEDULE="decision kucoin binance".split()
PEERS="decision feed original peers retained".split()


def save(name,raw,create):
    path=HERE/name
    if create and not path.exists():
        with path.open("xb") as f:
            f.write(raw)
    assert path.read_bytes()==raw,name
    return sha256(raw).hexdigest()


def export(name,rows,fields,create):
    buf=StringIO(newline="")
    out=csv.DictWriter(buf,fieldnames=fields,lineterminator="\n")
    out.writeheader()
    for row in rows:
        assert set(row)==set(fields)
        out.writerow({k:fmt(v) for k,v in row.items()})
    digest=save(name,buf.getvalue().encode("ascii"),create)
    print(name,len(rows),digest)
    return digest


def freeze(plan,create):
    assert plan==PLAN
    verified(HERE.parent/"Plan.md",plan)
    contract=dict(plan=plan,program=sha256(Path(__file__).read_bytes()).hexdigest(),
                  archive_checker=PRIOR_CODE,prices_checker=prior["CODE"],pins=lib["PINS"],
                  methods=["same feed only","other six positive count at least four","D-169 to D-1"],
                  schedule=SCHEDULE,peers=PEERS,outputs=TABLES,
                  cases=[[w,f,m] for w in START for f in FEEDS for m in (0,200)])
    return save("Frozen.json",(json.dumps(contract,indent=2)+"\n").encode(),create)


def nominations():
    digest=lib["sealed"]("progress50/source/Choices.json")["files"]["Picks.csv"]
    by_feed={f:{} for f in FEEDS}
    for index,row in enumerate(lib["table"](BASE/"source"/"Picks.csv",digest)):
        t=START["full"]+6*index
        assert row["decision"]==iso(t) and t<END
        for feed in FEEDS:
            symbol=row[feed]
            assert symbol in ("",*NAMES)
            by_feed[feed][t]=symbol
    assert all(list(rows)==list(range(START["full"],END,6)) for rows in by_feed.values())
    assert len(by_feed[FEEDS[0]])==1948
    return by_feed


def closes(feed,first):
    # The earliest possible lookup is ONE hour before the original 168-close input.
    # Do not read it for an initially blank choice.
    if feed=="kucoin":
        files=lib["sealed"]("venue_public/Manifest.json")["files"]
        assert set(files)=={s+".csv" for s in NAMES}
        for s in NAMES:
            name=s+".csv"
            rows=lib["table"](BASE.parent/"venue_public"/name,files[name])
            assert rows.fieldnames=="epoch open high low close volume turnover".split()
            result={}
            prev=None
            for row in rows:
                t,remainder=divmod(int(row["epoch"]),3600)
                assert not remainder and (prev is None or t>prev)
                prev=t
                if t>=END:
                    break
                if t<first:
                    continue
                o,h,l,c,v,q=map(Decimal,(row[k] for k in ("open","high","low","close","volume","turnover")))
                if all(z.is_finite() and z>0 for z in (o,h,l,c,v,q)) and l<=min(o,c)<=max(o,c)<=h:
                    result[t]=c
            yield s,result
    else:
        assert feed=="binance"
        loader=BASE/"transfer/history.py"
        verified(loader,lib["PINS"]["progress50/transfer/history.py"])
        tape,check=runpy.run_path(str(loader))["other"]()
        assert json.loads(json.dumps(check))==lib["sealed"]("progress50/transfer/Receipt.json")["extra_archive"]
        assert tape.zero<=first and END<=tape.end
        for s in NAMES:
            yield s,{t:Decimal(str(tape.bar(s+"USDT",t)[3])) for t in range(first,END)}


def evaluate(history,d,symbol):
    if not symbol:
        return "",""
    assert symbol in NAMES and set(history)==set(NAMES)
    start,stop=d-169,d-1
    above=0
    for name in NAMES:
        series=history[name]
        for t in range(start,d):
            p=series.get(t)
            if p is None or not p.is_finite() or p<=0:
                raise Withheld(t,"missing or invalid "+name+" history")
        if name!=symbol:
            above+=int(series[stop]>series[start])
    assert 0<=above<=6
    return (symbol if above>=4 else ""),above


def derive(create):
    originals=nominations()
    records={d:dict(decision=iso(d)) for d in range(START["full"],END,6)}
    diagnostics=[]
    for feed,picks in originals.items():
        assert picks[START["full"]]==""
        earliest=min(t for t,s in picks.items() if s)-169
        history=dict(closes(feed,earliest))
        assert list(history)==NAMES
        counts=Counter()
        for d,symbol in picks.items():
            choice,peers=evaluate(history,d,symbol)
            assert choice in ("",symbol)
            counts["blank" if not symbol else "kept" if choice else "removed"]+=1
            records[d][feed]=choice
            if symbol:
                diagnostics.append(dict(decision=iso(d),feed=feed,original=symbol,peers=peers,retained=int(bool(choice))))
        print(feed,"earliest required close",iso(earliest),dict(counts))
        del history
    assert len(records)==1948
    results=dict(schedule=export("Schedule.csv",list(records.values()),SCHEDULE,create),
                 peers=export("Peers.csv",diagnostics,PEERS,create))
    print("Scheduled",save("Scheduled.json",(json.dumps(results,indent=2)+"\n").encode(),create))


def schedules(digest,original):
    pins=json.loads(verified(HERE/"Scheduled.json",digest))
    schedules={f:{} for f in FEEDS}
    evidence={}
    for row in lib["table"](HERE/"Peers.csv",pins["peers"]):
        key=row["feed"],row["decision"]
        n=int(row["peers"])
        assert key not in evidence and 0<=n<=6 and int(row["retained"])==int(n>=4)
        evidence[key]=(row["original"],n)
    for i,row in enumerate(lib["table"](HERE/"Schedule.csv",pins["schedule"])):
        d=START["full"]+6*i
        assert row["decision"]==iso(d)
        for feed in FEEDS:
            pick=original[feed][d]
            if pick:
                recorded,n=evidence.pop((feed,iso(d)))
                assert recorded==pick and row[feed]==(pick if n>=4 else "")
            else:
                assert not row[feed]
            schedules[feed][d]=row[feed]
    assert not evidence and all(len(d)==1948 for d in schedules.values())
    return schedules


def synthetic():
    # Each symbol can be the proposed asset. Include all strict-count boundaries.
    checks=0
    assert evaluate(None,200,"")==("","")
    for ticker in NAMES:
        others=[s for s in NAMES if s!=ticker]
        prices={s:{t:Decimal(100) for t in range(31,200)} for s in NAMES}
        for n in range(7):
            for s in others:
                prices[s][199]=Decimal("100.0000000000000000001") if s in others[:n] else Decimal("100")
                prices[s][32]=Decimal("900")
                prices[s][200]=Decimal("1")
            for own in (1,100,1000):
                prices[ticker][199]=Decimal(own)
                assert evaluate(prices,200,ticker)==(ticker if n>=4 else "",n)
                checks+=1
        for s,t in ((ticker,31),(others[0],199),(others[-1],126)):
            dropped=prices[s].pop(t)
            try:
                evaluate(prices,200,ticker)
            except Withheld:
                checks+=1
            else:
                raise AssertionError("Missing history accepted")
            prices[s][t]=dropped
    assert checks==168
    print("168 synthetic threshold, self-exclusion and gap checks plus the blank case passed.")


if __name__=="__main__":
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
            and sys.version_info[:2]==(3,12)):
        raise SystemExit("Use Python 3.12 -B -I -S")
    action,*args=sys.argv[1:]
    assert action in ("test","seal","schedule")
    if action in ("test","seal"):
        synthetic()
        if action=="seal":
            print("Freeze",freeze(args[0],True))
    else:
        assert freeze(args[0],False)==args[1]
        try:
            derive(True)
        except Withheld as err:
            save("Withheld.txt",(str(err)+"\n").encode(),True)
            raise
