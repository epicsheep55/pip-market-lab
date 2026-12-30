"""Independent journal challenge. One local temporary sqlite file per scenario."""
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path
from threading import Barrier
import json, subprocess, sys, tempfile

here = Path(__file__).resolve().parent
assert __debug__ and sys.version_info[:2] == (3,12)
assert sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
sys.path.insert(0,str(here.parent))
import journal as j
sys.path.pop(0)

def encode(obj):
    return json.dumps(obj,separators=(",",":")).encode("ascii")

def amounts(cents, lots, sell):
    factor = D(".999") if sell else D("1.001")
    adjusted = (D(cents) * factor / 100).quantize(D(".01"),rounding=ROUND_FLOOR if sell else ROUND_CEILING)
    gross = adjusted * D(lots) / 100
    return int(gross*1_000_000), int(gross*factor*1_000_000_000)

def order(sell, cents=None, lots=61, delay=1):
    due = 694800 if sell else 608400
    cents = cents if cents is not None else (102 if sell else 99)
    fee, _ = amounts(cents,lots,sell)
    obj = dict(j.IDENTITY,quote=dict(side="bid" if sell else "ask",stamp=due,received=due+delay,
               cents=cents,lots=lots,depth=68,fee=fee,complete=True))
    if sell:
        obj["lows"] = [[608400+i*3600,96] for i in range(24)]
    return obj

BUY, WIN, LOSS = encode(order(False)), encode(order(True)), encode(order(True,99))
debit = amounts(99,61,False)[1]
win = amounts(102,61,True)[1]
loss = amounts(99,61,True)[1]
assert (debit,win,loss)==(610610000,615483900,597202200)

def check(r,state):
    expected = {"ready":(0,None,None),"rejected":(1,None,None),"pending":(1,debit,None),
                "unresolved":(2,debit,None),"gain":(2,debit,win),"loss":(2,debit,loss)}
    assert r["state"] == ("fixture only" if state in ("gain","loss") else state),r
    assert r["unseen"] == 0 and (r["events"],r["debit"],r["credit"]) == expected[state],r

def blocked(fn,*args,error=j.Reused):
    try:
        fn(*args)
    except error:
        return
    raise AssertionError("slot reused")

def child_read(path):
    completed = subprocess.run([sys.executable,"-B","-I","-S",str(Path(__file__).resolve()),
                               "read",str(path)],capture_output=True,text=True,check=True)
    return json.loads(completed.stdout)

def malformed(sell):
    raw = WIN if sell else BUY
    yield "missing",None
    for key,data in (("utf8",b"\xff"),("invalid",b"{"),("truncated",raw[:-1]),("oversize",raw.ljust(8193)),
                     ("null",b"null"),("array",b"[]"),("trailing",raw+raw)):
        yield key,data
    for key in (b'"slot"',b'"sl\\u006ft"'):
        yield "root "+str(key), b"{"+key+b':"old",'+raw[1:]
    for key in (b'"lots"',b'"l\\u006fts"'):
        yield "nested "+str(key), raw.replace(b'"lots":',key+b':60,"lots":')
    for value in (b'"61"',b'61.0',b'61e0',b'61.5',b'true',b'false',b'null',b'NaN',b'0',b'-61'):
        yield "lots "+str(value),raw.replace(b'"lots":61',b'"lots":'+value)
    for lots in (60,62):
        yield "wrong size with consistent fee "+str(lots),encode(order(sell,lots=lots))
    due = 694800 if sell else 608400
    for field,value in (("depth",60),("complete",False),("complete",1),("stamp",due-1),
                        ("stamp",due+1),("received",due-1),("received",due+3),
                        ("fee",1),("side","ask" if sell else "bid")):
        obj=order(sell)
        obj["quote"][field]=value
        yield (field,str(value)),encode(obj)
    for field in j.IDENTITY:
        yield field,encode(order(sell)|{field:"other"})
    yield "mislabeled",raw.replace(b'"quote":',b'"other":')
    if sell:
        for hour in (0,11,23):
            for kind in ("stop","gap","short","repeated hour"):
                obj=order(True)
                lows=obj["lows"]
                if kind=="short":
                    lows.pop(hour)
                elif kind=="repeated hour":
                    lows[hour][0]=lows[(hour+1)%24][0]
                else:
                    lows[hour][1]=85 if kind=="stop" else 70
                yield (hour,kind),encode(obj)

def exercise(folder):
    tested={}
    def new(name):
        assert name not in tested
        path=folder / ("case%03d.sqlite" % len(tested))
        tested[name]=path
        j.create(path)
        check(j.read(path),"ready")
        return path
    def terminal(path,r,state):
        check(r,state)
        blocked(j.enter,path,BUY)
        blocked(j.exit_attempt,path,WIN)
        assert j.read(path)==r
    for state,payload in (("gain",WIN),("loss",LOSS),("unresolved",None)):
        path=new(("restart",state))
        blocked(j.exit_attempt,path,WIN)
        pending=j.enter(path,BUY)
        check(pending,"pending")
        blocked(j.create,path,error=FileExistsError)
        assert child_read(path)==pending
        blocked(j.enter,path,BUY)
        r=j.exit_attempt(path,payload)
        terminal(path,r,state)
        assert child_read(path)==r
    for lag in (0,2):
        path=new(("deadline",lag))
        buy,sale=order(False,delay=lag),order(True,delay=lag)
        buy["quote"]["depth"]=sale["quote"]["depth"]=61
        sale["lows"][0][1]=86
        check(j.enter(path,encode(buy)),"pending")
        terminal(path,j.exit_attempt(path,encode(sale)),"gain")
    for sell in (False,True):
        before=len(tested)
        for label,raw in malformed(sell):
            path=new(("sale" if sell else "buy",label))
            if sell:
                check(j.enter(path,BUY),"pending")
                r=j.exit_attempt(path,raw)
                terminal(path,r,"unresolved")
                if isinstance(label,tuple) and label[1] in ("stop","gap"):
                    assert r["reason"]=="stop at hour "+str(label[0])
            else:
                terminal(path,j.enter(path,raw),"rejected")
            if str(label).startswith(("root","nested")):
                assert r["reason"]=="duplicate field" if sell else j.read(path)["reason"]=="duplicate field"
        print("Invalid exits" if sell else "Invalid entries",len(tested)-before)
    path=new("competing exits")
    check(j.enter(path,BUY),"pending")
    barrier=Barrier(2)
    def finish(raw):
        barrier.wait(timeout=3)
        try:
            return j.exit_attempt(path,raw)
        except j.Reused:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(finish,[LOSS,WIN]))
    assert results.count(None)==1
    i=results.index(None)
    terminal(path,results[1-i],"loss" if i else "gain")
    print("Scenarios",len(tested),"including three restart cases, two boundaries and one competing finalization")
    print("Unseen observations 0")

if __name__=="__main__":
    if len(sys.argv)>1:
        path=Path(sys.argv[2]).resolve()
        assert sys.argv[1]=="read" and path.parent.parent==here and path.suffix==".sqlite"
        print(json.dumps(j.read(path)))
    else:
        with tempfile.TemporaryDirectory(dir=here) as work:
            exercise(Path(work))
