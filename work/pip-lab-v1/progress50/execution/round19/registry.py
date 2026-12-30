"""One operator-bound, synthetic research slot. No selectable ledger or market I/O."""
from contextlib import contextmanager, closing
from dataclasses import dataclass
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import re
import sqlite3
import uuid

HERE = Path(__file__).resolve().parent
SERIES = "pip.synthetic.weekly.v1"
LEDGER, WITNESS = "registry.sqlite", "witness.sqlite"
old = HERE.parent / "round5/journal.py"
if sha256(old.read_bytes()).hexdigest() != "d5f270650d796f861e8c6a6ed558434348df88ce0b6fc5a6a308ffa4ea22fded":
    raise RuntimeError("Unexpected prior method")
spec = importlib.util.spec_from_file_location("checked_fixture_math", old)
j = importlib.util.module_from_spec(spec)
spec.loader.exec_module(j)
Reused = j.Reused


class Conflict(ValueError):
    """No trustworthy local state. Do not reset or create a replacement."""


@dataclass(frozen=True)
class Binding:
    root: Path
    ticket: str


def require(ok):
    if not ok:
        raise Conflict("assignment or receipt mismatch")


def paths(root):
    root = Path(root)
    require(root.is_absolute() and root == root.resolve() and root.is_dir()
            and root.is_relative_to(HERE) and root != HERE)
    return root/LEDGER, root/WITNESS


def identity(files):
    result = []
    for f in files:
        require(f.is_file() and f.resolve() == f and not f.is_symlink())
        info = f.stat()
        require(info.st_ino and info.st_nlink == 1)
        result.append((str(f),info.st_dev,info.st_ino))
    return result


def digest(*values):
    return sha256(json.dumps(values,ensure_ascii=True,separators=(",",":")).encode()).hexdigest()


@contextmanager
def transaction(files):
    ids = identity(files)
    uris = [p.as_uri()+"?mode=rw" for p in files]  # never recreate missing files
    with closing(sqlite3.connect(uris[0],uri=True,isolation_level=None,timeout=5)) as db:
        db.execute("ATTACH DATABASE ? AS witness",(uris[1],))
        for schema in ("main","witness"):
            require(db.execute(f"PRAGMA {schema}.journal_mode").fetchone()==("delete",))
            db.execute(f"PRAGMA {schema}.synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        require(ids == identity(files))
        yield db,ids
        require(ids == identity(files))
        db.execute("COMMIT")


def issue(folder):
    """Operator-only fixture initialization. Keep the returned binding across restarts."""
    files = paths(folder)
    for parent in files[0].parent.parents:
        if parent == HERE:
            break
        require(not any((parent/name).exists() for name in (LEDGER,WITNESS)))
    require(not any(f.exists() for f in files))
    for f in files:
        with f.open("xb"):
            pass
    with transaction(files) as (db,ids):
        nonce = uuid.uuid4().hex
        ticket = digest(SERIES,j.SLOT,ids,nonce)
        db.execute("CREATE TABLE assignment(nonce TEXT) STRICT")
        db.execute("INSERT INTO assignment VALUES(?)",(nonce,))
        db.execute("""CREATE TABLE events(
            series TEXT, slot TEXT, seq INTEGER CHECK(seq IN(1,2)), label TEXT NOT NULL,
            state TEXT NOT NULL, reason TEXT NOT NULL, raw_digest TEXT NOT NULL,
            price INTEGER, lots INTEGER, amount INTEGER, PRIMARY KEY(series,slot,seq)
        ) STRICT""")
        db.execute("CREATE TABLE witness.proofs(seq INTEGER PRIMARY KEY, digest TEXT NOT NULL) STRICT")
        db.execute("INSERT INTO witness.proofs VALUES(0,?)",(ticket,))
    return Binding(files[0].parent,ticket)


def checked(db,ids,binding):
    config = db.execute("SELECT nonce FROM assignment").fetchall()
    require(len(config)==1 and binding.ticket == digest(SERIES,j.SLOT,ids,config[0][0]))
    events = db.execute("SELECT * FROM events ORDER BY seq").fetchall()
    proofs = db.execute("SELECT seq,digest FROM witness.proofs ORDER BY seq").fetchall()
    require(len(events)<=2 and proofs == [(0,binding.ticket)] +
            [(i,digest(binding.ticket,row)) for i,row in enumerate(events,1)])
    for i,row in enumerate(events,1):
        require(row[:3] == (SERIES,j.SLOT,i))
    if len(events)==2:
        require(events[0][4]=="pending" and events[1][3]==events[0][3])
    return events


def summary(events):
    return j.receipt([(r[2],r[4],r[5],r[7],r[8],r[9]) for r in events])


def read(binding):
    with transaction(paths(binding.root)) as (db,ids):
        return summary(checked(db,ids,binding))


def _append(binding,label,raw,sale):
    require(type(label) is str and re.fullmatch(r"[A-Za-z0-9 _.-]{1,80}",label))
    with transaction(paths(binding.root)) as (db,ids):
        events = checked(db,ids,binding)
        if not sale and events:
            raise Reused("entry already consumed")
        if sale and (len(events)!=1 or events[0][4]!="pending" or events[0][3]!=label):
            raise Reused("no corresponding pending purchase")
        try:
            obj = j.parse(raw,sale)
            if sale:
                j.no_breach(obj["lows"],events[0][7])
            px,qty,value = j.quote(obj,sale,events[0][8] if sale else None)
            state,reason = ("fixture only" if sale else "pending"),""
        except (ValueError,RecursionError):
            px = qty = value = None
            state,reason = ("unresolved" if sale else "rejected"),"invalid or missing observation"
        fingerprint = sha256(raw).hexdigest() if type(raw) is bytes else "absent"
        seq = len(events)+1
        row = (SERIES,j.SLOT,seq,label,state,reason,fingerprint,px,qty,value)
        db.execute("INSERT INTO events VALUES(?,?,?,?,?,?,?,?,?,?)",row)
        db.execute("INSERT INTO witness.proofs VALUES(?,?)",(seq,digest(binding.ticket,row)))
        return summary(checked(db,ids,binding))


def enter(binding,label,raw):
    return _append(binding,label,raw,False)


def exit_attempt(binding,label,raw):
    return _append(binding,label,raw,True)
