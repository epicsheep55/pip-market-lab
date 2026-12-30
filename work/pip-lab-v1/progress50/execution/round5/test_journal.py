"""Foreground synthetic checks. Run with Python 3.12 -B -I -S."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import journal as j
sys.path.pop(0)
assert __debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode


def fixture(sale=False):
    due = j.DUE if sale else j.ENTRY
    q = dict(side="bid" if sale else "ask", stamp=due, received=due+1,
             cents=102 if sale else 99, lots=61, depth=68,
             fee=616100 if sale else 610000, complete=True)
    result = dict(**j.IDENTITY, quote=q)
    if sale:
        result["lows"] = [[j.ENTRY+i*j.H,96] for i in range(24)]
    return json.dumps(result,separators=(",",":")).encode()


def refuses(error, fn, *args):
    try:
        fn(*args)
    except error:
        return
    raise AssertionError("unexpected acceptance")


def child(action, path):
    assert path.parent.parent == HERE and path.parent.name.startswith("probe-")
    if action == "buy":
        assert j.enter(path,fixture())["debit"] == 610610000
    elif action == "reopen":
        assert j.read(path)["state"] == "pending"
        refuses(j.Reused,j.enter,path,fixture())
    elif action == "interrupt":
        db = sqlite3.connect(j.target(path).as_uri()+"?mode=rw",uri=True)
        db.execute("BEGIN IMMEDIATE")
        db.execute("INSERT INTO events VALUES(2,'unfinished','','',NULL,NULL,NULL)")
        os._exit(0)  # abandon only this private, uncommitted synthetic row
    elif action == "sell":
        assert j.exit_attempt(path,fixture(True))["credit"] == 615483900
    elif action == "late":
        assert j.read(path)["debit"] == 610610000
        refuses(j.Reused,j.exit_attempt,path,fixture(True))
    else:
        raise ValueError("test action")


def restart(action,path):
    subprocess.run([sys.executable,"-B","-I","-S",__file__,action,str(path)],check=True,timeout=15)


def run(folder):
    path = folder/"restart.sqlite"
    j.create(path)
    refuses(j.Reused,j.exit_attempt,path,fixture(True))
    restart("buy",path)
    pending = j.read(path)
    assert pending == dict(state="pending",reason="",debit=610610000,credit=None,events=1,unseen=0)
    refuses(FileExistsError,j.create,path)
    restart("reopen",path)
    restart("interrupt",path)
    assert j.read(path) == pending
    restart("sell",path)
    restart("late",path)
    assert j.read(path) == dict(state="fixture only",reason="",debit=610610000,
                                credit=615483900,events=2,unseen=0)
    print("Restart, uncommitted interruption, valid sale and duplicate checks passed.")

    sale = fixture(True)
    bad = [None,b"",b"{",b"\xff",b"["*1100+b"]"*1100,b" "*8193,
           sale.replace(b'"quote":',b'"quote":null,"quote":'),
           sale.replace(b'"lots":61',b'"l\\u006fts":60,"lots":61'),
           sale.replace(b'"fee":616100',b'"fee":616100.0'),
           sale.replace(b'"lots":61',b'"lots":true'),
           sale.replace(b'"depth":68',b'"depth":60'),
           sale.replace(b'"complete":true',b'"complete":false'),
           sale.replace(b'"cents":102',b'"cents":NaN'),
           sale.replace(b'"pair":"SOL-USDT"',b'"pair":"SOL-USDC"'),
           sale.replace(b'"lots":61',b'"lots":60').replace(b'616100',b'606000'),
           sale.replace(b'[608400,96],',b''),
           sale.replace(b'[608400,96]',b'[608400,84]'),
           sale.replace(b'[612000,96]',b'[612000,85]').replace(b'[615600,96]',b'[615600,80]')]
    for i,raw in enumerate(bad):
        p = folder/f"blocked-{i}.sqlite"
        j.create(p)
        assert j.enter(p,fixture()) == pending
        blocked = j.exit_attempt(p,raw)
        assert blocked["state"] == "unresolved" and blocked["debit"] == pending["debit"]
        assert blocked["credit"] is None and blocked["events"] == 2 and blocked["unseen"] == 0
        refuses(j.Reused,j.exit_attempt,p,sale)
        assert j.read(p) == blocked
    assert blocked["reason"] == "stop at hour 1"
    restart("late",p)
    print(len(bad),"unresolved exits retained debit, gave no credit and refused replacement.")
    print("Unseen market observations 0.")


if __name__ == "__main__":
    if len(sys.argv) == 3:
        child(sys.argv[1], Path(sys.argv[2]))
    else:
        with tempfile.TemporaryDirectory(dir=HERE,prefix="probe-") as tmp:
            run(Path(tmp))
