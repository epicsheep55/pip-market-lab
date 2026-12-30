"""Independent synthetic registry challenge. No user records or active services."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from contextlib import contextmanager
import json, sqlite3, subprocess, sys, tempfile

HERE = Path(__file__).resolve().parent
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
assert sys.version_info[:2] == (3,12)
sys.path.insert(0, str(HERE.parent))
import registry as api
sys.path.pop(0)
NAMES = (api.LEDGER,api.WITNESS)
def raw(sell=False, loss=False):
    stamp = 694800 if sell else 608400
    q = dict(side="bid" if sell else "ask",stamp=stamp,received=stamp+1,lots=61,depth=68,
             cents=99 if not sell or loss else 102,complete=True,
             fee=610000 if not sell else 597800 if loss else 616100)
    obj = dict(slot="weekly-001",source="fixture-spot-USDT",pair="SOL-USDT",
               prior="synthetic-week-168-v1",quote=q)
    if sell:
        obj["lows"] = [[608400+i*3600,96] for i in range(24)]
    return json.dumps(obj,separators=(",",":")).encode()
BUY, GAIN, LOSS = raw(), raw(True), raw(True,True)
BAD = GAIN.replace(b'"lots":',b'"l\\u006fts":60,"lots":')
LABEL = "weekly"
def verify(row, state):
    money = {"ready":(0,None,None),"rejected":(1,None,None),"pending":(1,610610000,None),
             "unresolved":(2,610610000,None),"gain":(2,610610000,615483900),
             "loss":(2,610610000,597202200)}
    assert row["state"] == ("fixture only" if state in ("gain","loss") else state), row
    assert row["unseen"]==0 and (row["events"],row["debit"],row["credit"])==money[state], row

def denied(error, action,*args):
    try:
        action(*args)
    except error:
        return
    raise AssertionError("unexpected acceptance "+action.__name__)

@contextmanager
def assigned():
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        p = Path(tmp).resolve()
        assert p.parent==HERE
        b = api.issue(p)
        verify(api.read(b),"ready")
        yield b

def reopen(b):
    return api.Binding(Path(str(b.root)),str(b.ticket))

def reader(b):
    child = subprocess.run([sys.executable,"-B","-I","-S",str(Path(__file__).resolve()),"read"],
                           input=json.dumps([str(b.root),b.ticket]),text=True,capture_output=True,check=True)
    return json.loads(child.stdout)

def buy(b):
    verify(api.enter(b,LABEL,BUY),"pending")

def lifecycle(state,payload):
    with assigned() as b:
        denied(api.Reused,api.exit_attempt,b,LABEL,GAIN)
        buy(b)
        verify(reader(b),"pending")
        denied(api.Conflict,api.issue,b.root)
        for name in ("Weekly","weekly ","other",api.SERIES):
            denied(api.Reused,api.enter,reopen(b),name,BUY)
            denied(api.Reused,api.exit_attempt,reopen(b),name,GAIN)
        denied(api.Conflict,api.enter,b,"other/name",BUY)
        verify(api.read(b),"pending")
        receipt = api.exit_attempt(reopen(b),LABEL,payload)
        verify(receipt,state)
        for name in (LABEL,"renamed","weekly.2"):
            denied(api.Reused,api.enter,reopen(b),name,BUY)
            denied(api.Reused,api.exit_attempt,reopen(b),name,GAIN)
        assert reader(b)==receipt

def rejected():
    with assigned() as b:
        verify(api.enter(b,LABEL,None),"rejected")
        denied(api.Reused,api.enter,reopen(b),"fresh",BUY)
        denied(api.Reused,api.exit_attempt,reopen(b),LABEL,GAIN)
        verify(reader(b),"rejected")

def files(b):
    return tuple(b.root / name for name in NAMES)

def conflict(b):
    errs=(api.Conflict,sqlite3.DatabaseError)
    denied(errs,api.read,b)
    denied(errs,api.enter,b,"other",BUY)
    denied(errs,api.exit_attempt,b,LABEL,GAIN)

def substitution(kind,i):
    with assigned() as b, assigned() as other:
        buy(b)
        p = files(b)[i]
        baseline = p.read_bytes()
        temp = b.root/"other.sqlite"
        if kind in ("missing","copy"):
            p.rename(temp)
            if kind=="copy":
                p.write_bytes(baseline)
            conflict(b)
            temp.replace(p)
        elif kind=="hardlink":
            temp.hardlink_to(p)
            conflict(b)
            temp.unlink()
        else:
            p.write_bytes(files(other)[i].read_bytes() if kind=="foreign" else b"invalid database"*10)
            conflict(b)
            p.write_bytes(baseline)
        verify(api.read(b),"pending")
        verify(api.read(other),"ready")

def nested():
    with assigned() as b:
        buy(b)
        verify(api.exit_attempt(b,LABEL,None),"unresolved")
        with tempfile.TemporaryDirectory(dir=b.root) as child:
            child=Path(child)
            inner=child/"weekly"
            inner.mkdir()
            for proposal in (child,inner):
                denied(api.Conflict,api.issue,proposal)
                assert not any((proposal/name).exists() for name in NAMES)
        verify(reader(b),"unresolved")

def other_binding():
    with assigned() as b, assigned() as other:
        buy(b)
        conflict(api.Binding(other.root,b.ticket))
        conflict(api.Binding(b.root,other.ticket))
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            for f in files(b):
                (Path(tmp)/f.name).write_bytes(f.read_bytes())
            conflict(api.Binding(Path(tmp),b.ticket))
        verify(reader(b),"pending")
        verify(reader(other),"ready")

def stale(indices):
    with assigned() as b:
        buy(b)
        pending = [f.read_bytes() for f in files(b)]
        verify(api.exit_attempt(b,LABEL,None),"unresolved")
        unresolved = [f.read_bytes() for f in files(b)]
        for i in indices:
            files(b)[i].write_bytes(pending[i])
        if len(indices)==1:
            conflict(b)
            for i in indices:
                files(b)[i].write_bytes(unresolved[i])
            verify(reader(b),"unresolved")
        else:
            # Restoring both old files in place preserves the operator binding.
            verify(reader(b),"pending")
            verify(api.exit_attempt(reopen(b),LABEL,GAIN),"gain")
            verify(reader(b),"gain")

BUSY=[]
def race(stage):
    with assigned() as b:
        if stage!="entry":
            buy(b)
        verify(reader(b),"ready" if stage=="entry" else "pending")
        barrier = Barrier(2)
        def attempt(i):
            binding=reopen(b)
            barrier.wait(timeout=4)
            try:
                if stage=="entry":
                    return api.enter(binding,(LABEL,"renamed")[i],BUY)
                return api.exit_attempt(binding,LABEL,((LOSS if stage=="loss" else None),GAIN)[i])
            except api.Reused:
                return None
            except sqlite3.OperationalError as exc:
                if "locked" not in str(exc) and "busy" not in str(exc):
                    raise
                BUSY.append(stage)
                return None
        with ThreadPoolExecutor(max_workers=2) as pool:
            out=list(pool.map(attempt,[0,1]))
        assert out.count(None)==1
        winner=1-out.index(None)
        expected="pending" if stage=="entry" else "gain" if winner else "loss" if stage=="loss" else "unresolved"
        verify(out[winner],expected)
        assert reader(b)==out[winner]
        denied(api.Reused,api.enter,b,"third",BUY)
        if stage!="entry":
            denied(api.Reused,api.exit_attempt,b,LABEL,GAIN)

def run():
    counts={}
    def passed(group,fn,*args):
        fn(*args)
        counts[group]=counts.get(group,0)+1
    for state,payload in (("gain",GAIN),("loss",LOSS),("unresolved",None),("unresolved",BAD)):
        passed("lifecycle",lifecycle,state,payload)
    passed("lifecycle",rejected)
    passed("binding",other_binding)
    passed("binding",nested)
    for i in range(2):
        for kind in ("missing","copy","hardlink","foreign","corrupt"):
            passed("substitution",substitution,kind,i)
        passed("one_file_rollback",stale,(i,))
    for stage in ("entry","loss","missing"):
        passed("concurrency",race,stage)
    stale((0,1))
    result=dict(passed=sum(counts.values()),failed=0,cases=counts,busy=len(BUSY),unseen=0,
                boundary={"cases":1,"restored_both_in_place":"unresolved reverted to pending, new gain accepted",
                          "independent_history_required":True})
    print(json.dumps(result,indent=2))

if __name__=="__main__":
    if len(sys.argv)>1:
        root,ticket=json.loads(sys.stdin.read())
        assert sys.argv[1]=="read" and Path(root).resolve().parent==HERE
        print(json.dumps(api.read(api.Binding(Path(root),ticket))))
    else:
        run()

