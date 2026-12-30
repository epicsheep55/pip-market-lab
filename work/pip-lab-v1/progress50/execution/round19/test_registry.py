"""Foreground-only tests using private, disposable synthetic assignments."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from threading import Barrier

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import registry as r
sys.path.pop(0)
sys.path.insert(0,str(HERE.parent/"round5"))
from test_journal import fixture
sys.path.pop(0)
assert __debug__ and sys.flags.isolated and sys.flags.no_site
BUY, SELL = fixture(), fixture(True)
LABEL = "weekly"


def once(b,stage,label):
    try:
        if stage=="buy":
            return r.enter(b,label,BUY)["state"]
        if stage=="sell":
            return r.exit_attempt(b,label,SELL)["state"]
        if stage=="interrupt":
            with r.transaction(r.paths(b.root)) as (db,ids):
                r.checked(db,ids,b)
                db.execute("DELETE FROM witness.proofs WHERE seq=1")
                os._exit(0)  # Abandon only this uncommitted synthetic change.
        assert stage=="read"
        return r.read(b)
    except r.Reused:
        return "duplicate"


def fresh(b,stage="read",label=LABEL):
    reply = subprocess.run([sys.executable,"-B","-I","-S",str(Path(__file__).resolve()),
                            "child",str(b.root),b.ticket,stage,label],timeout=20,
                           capture_output=True,text=True,check=True)
    return json.loads(reply.stdout) if stage!="interrupt" else None


def contend(b,stage,labels):
    gate = Barrier(2)
    def call(label):
        gate.wait(timeout=5)
        return fresh(b,stage,label)
    with ThreadPoolExecutor(max_workers=2) as joined:
        return list(joined.map(call,labels))


def exercise(folder):
    checks = []
    def confirm(name,ok):
        assert ok and name not in checks,name
        checks.append(name)
    def blocked(name,fn,*args):
        try:
            fn(*args)
        except (r.Conflict,r.Reused,sqlite3.DatabaseError):
            confirm(name,True)
        else:
            raise AssertionError(name)
    def new(label):
        path=folder/label
        path.mkdir()
        return r.issue(path)

    b = new("assigned")
    main,proof = r.paths(b.root)
    before = [f.read_bytes() for f in (main,proof)]
    names = [LABEL,"another name"]
    results = contend(b,"buy",names)
    confirm("two processes, one entry",sorted(results)==["duplicate","pending"])
    winner = names[results.index("pending")]
    other = names[results.index("duplicate")]
    pending = fresh(b)
    confirm("restart retained debit",pending["debit"]==610610000 and pending["credit"] is None)
    confirm("alias refused on restart", fresh(b,"buy",other)=="duplicate")
    confirm("alias cannot supply sale",fresh(b,"sell",other)=="duplicate")
    blocked("no reissue",r.issue,b.root)
    nested=b.root/"renamed"
    nested.mkdir()
    blocked("no nested assignment",r.issue,nested)
    blocked("wrong ticket",r.read,r.Binding(b.root,"0"*64))
    fresh(b,"interrupt")
    confirm("aborted witness write rolled back",fresh(b)==pending)

    # Relocate the complete temporary assignment without changing file IDs.
    moved=folder/"relocated"
    assert folder.resolve().parent==HERE and folder.name.startswith("isolated-")
    assert b.root.resolve().parent==folder and moved.resolve().parent==folder and not moved.exists()
    b.root.rename(moved)
    blocked("original assignment unavailable after move",r.read,b)
    blocked("same ticket unusable at moved path",r.read,r.Binding(moved,b.ticket))
    assert moved.resolve().parent==folder and b.root.resolve().parent==folder and not b.root.exists()
    moved.rename(b.root)
    confirm("original assignment intact after return",fresh(b)==pending)

    # Replace each closed file with a byte-identical clone at the assigned path.
    for i,f in enumerate((main,proof)):
        original = f.with_suffix(".saved")
        f.rename(original)
        blocked("missing "+f.name,r.read,b)
        assert not f.exists()
        shutil.copyfile(original,f)
        blocked("copy "+f.name,r.read,b)
        original.replace(f)
        current = f.read_bytes()
        f.write_bytes(before[i])  # Keep file identity but restore one stale image.
        blocked("stale "+f.name,r.enter,b,other,BUY)
        f.write_bytes(current)
        confirm("recovered "+f.name,r.read(b)==pending)
    confirm("concurrent sales, one result",sorted(contend(b,"sell",[winner,winner]))==
            ["duplicate","fixture only"])
    closed=fresh(b)
    confirm("one credit persisted",closed["credit"]==615483900 and closed["events"]==2)

    unresolved=new("unresolved")
    r.enter(unresolved,LABEL,BUY)
    waiting=r.exit_attempt(unresolved,LABEL,None)
    confirm("unpriced debit retained",waiting["state"]=="unresolved" and
            waiting["debit"]==610610000 and waiting["credit"] is None)
    confirm("no fallback after restart",fresh(unresolved,"buy","replacement")=="duplicate" and
            fresh(unresolved,"sell")== "duplicate" and fresh(unresolved)==waiting)
    blocked("foreign assignment",r.read,r.Binding(unresolved.root,b.ticket))

    # A complete, coherent rewind of BOTH files is outside the local guarantee.
    limit=new("rewind")
    files=r.paths(limit.root)
    snapshots=[f.read_bytes() for f in files]
    r.enter(limit,LABEL,BUY)
    for f,payload in zip(files,snapshots,strict=True):
        f.write_bytes(payload)
    assert fresh(limit)["state"]=="ready"
    assert fresh(limit,"buy","renamed")=="pending"
    return dict(series=r.SERIES,slot=r.j.SLOT,checks=checks,passed=len(checks),synthetic_only=True,
                unseen=0,local_rollback_counterexample={"restored_both_in_place":True,
                "same_slot_reopened":True,"external_high_water_mark":False})


if __name__=="__main__":
    if sys.argv[1:2]==["child"]:
        _,_,root,ticket,stage,label=sys.argv
        folder=Path(root)
        assert folder.parent.parent == HERE and folder.parent.name.startswith("isolated-")
        print(json.dumps(once(r.Binding(folder,ticket),stage,label)))
    else:
        assert sys.argv[1:] in ([],["--record"])
        with tempfile.TemporaryDirectory(dir=HERE,prefix="isolated-") as root:
            report=exercise(Path(root))
        data=(json.dumps(report,indent=2,sort_keys=True)+"\n").encode()
        output=HERE/"Checks.json"
        if sys.argv[1:]:
            with output.open("xb") as f:
                f.write(data)
        if output.exists():
            assert output.read_bytes()==data
        print(data.decode())
