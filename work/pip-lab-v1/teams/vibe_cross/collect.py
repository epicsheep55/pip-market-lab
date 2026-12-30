"""Freeze rules. Read only monthly public BTCUSDT daily archives and checksums."""
import datetime as dt
import hashlib
import http.client
import json
from pathlib import Path
import re
import sys
import time

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parents[2] / "pip-eight-evidence" / "macro-archive"
CACHE = ROOT / "archive"
MONTHS = [f"{y}-{m:02d}" for y in range(2023, 2027) for m in range(1, 13)
          if (2023, 11) <= (y, m) <= (2026, 11)]
HOST = "data.binance.vision"
PREFIX = "/data/spot/monthly/klines/BTCUSDT/1d/"


def check(ok, message="check failed"):
    if not ok:
        raise ValueError(message)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def utc():
    return dt.datetime.now(dt.UTC).isoformat()


def save(file, value):
    check(file.resolve() == file and file.parent in (ROOT, CACHE))
    if not isinstance(value, bytes):
        value = (json.dumps(value, indent=2, sort_keys=True, allow_nan=False)+"\n").encode()
    if not file.exists():
        with file.open("xb") as out:
            out.write(value)
    check(file.read_bytes() == value, "prior evidence differs: "+file.name)
    return sha(value)


def filespec():
    return {name:sha((ROOT/name).read_bytes()) for name in ["Plan.md", "collect.py"]}


def freeze():
    check(len(MONTHS)==37 and not (ROOT/"Freeze.json").exists())
    pairs = {}
    for month in MONTHS:
        name = "BTCUSDT-1h-"+month+".zip"
        a = OLD/name
        b = OLD/(name+".CHECKSUM")
        check(a.resolve()==a and b.resolve()==b)
        pairs[month] = [sha(a.read_bytes()),sha(b.read_bytes())]
        check(b.read_bytes().decode("ascii").split()==[pairs[month][0],name])
    print(save(ROOT/"Freeze.json", dict(utc=utc(), protocol=filespec(), hourly=pairs,
        source="https://"+HOST+PREFIX, months=MONTHS,
        readme_sha256="c441df1100b72a9d839d77ed794526fb2e1e3c9a2a28b2eacebce3d730a138dd")))


def verify(pin):
    manifest=(ROOT/"Freeze.json").read_bytes()
    check(sha(manifest)==pin,"freeze hash")
    doc=json.loads(manifest)
    check(doc['protocol']==filespec() and doc['months']==MONTHS)
    return doc


def collect(pin):
    verify(pin)
    check(not (ROOT/"Collection.json").exists())
    CACHE.mkdir(exist_ok=True)
    check(CACHE.resolve()==CACHE)
    session = http.client.HTTPSConnection(HOST,timeout=15)
    record=[]
    last=0
    def fetch(name,limit):
        nonlocal last
        path=CACHE/name
        if path.is_file():
            check(path.resolve()==path and 0<path.stat().st_size<=limit)
            return path.read_bytes()
        gap=1.68-(time.monotonic()-last)
        if gap>0:
            time.sleep(gap)
        last=time.monotonic()
        note=dict(utc=utc(),file=name)
        record.append(note)
        session.request("GET", PREFIX+name,headers={"Accept-Encoding":"identity",
                        "User-Agent":"PipResearchArchive/1.0"})
        reply=session.getresponse()
        note["status"]=reply.status
        check(reply.status == 200, "HTTP "+str(reply.status))
        payload=reply.read(limit+1)
        check(0<len(payload)<=limit,"length")
        if reply.getheader("Content-Length"):
            check(int(reply.getheader("Content-Length"))==len(payload),"truncated response")
        note.update(bytes=len(payload),sha256=sha(payload))
        return payload
    pairs={}
    issue=None
    for month in MONTHS:
        name=f"BTCUSDT-1d-{month}.zip"
        try:
            proof=fetch(name+".CHECKSUM",256)
            check(re.fullmatch(rb"[0-9a-f]{64}\s+"+re.escape(name.encode())+rb"\s*",proof),"bad checksum record")
            blob=fetch(name,60000)
            check(proof.decode("ascii").split()==[sha(blob),name],"bad daily checksum")
        except (OSError,http.client.HTTPException) as err:
            issue=dict(month=month,reason=type(err).__name__)
            break
        except ValueError as err:
            if not str(err).startswith("HTTP "):
                raise
            issue=dict(month=month,reason=str(err))
            break
        pairs[month]=[save(CACHE/name,blob),save(CACHE/(name+".CHECKSUM"),proof)]
        print("verified",month,flush=True)
    session.close()
    verify(pin)
    obj=dict(freeze=pin,finished=utc(),daily=pairs,log=record,issue=issue,
             fallback=[m for m in MONTHS if m not in pairs])
    print("collection",save(ROOT/"Collection.json",obj),"daily",len(pairs),"stop",issue)


if __name__=="__main__":
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
          __debug__ and sys.version_info[:2]==(3,12))
    if sys.argv[1:]==["freeze"]:
        freeze()
    elif len(sys.argv)==3 and sys.argv[1]=="collect":
        collect(sys.argv[2])
    else:
        raise SystemExit("freeze or collect FREEZE_SHA256")
