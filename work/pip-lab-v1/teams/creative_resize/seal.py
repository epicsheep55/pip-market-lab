"""PIP-175 one-time scope and input hashes, with strict reruns."""
from datetime import datetime, UTC
from hashlib import sha256
from pathlib import Path
import csv
import io
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
SOURCE = LAB/"three_places"
PIN = "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8"


def need(value,message):
    if not value:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def preserve(path,data):
    if path.exists():
        need(path.read_bytes()==data,"Different existing record "+str(path))
    else:
        with path.open("xb") as handle:
            handle.write(data)


def lock(name,data):
    path = HERE/name
    if path.exists():
        need(load(path)["sealed"]==data, "Changed seal "+name)
    else:
        preserve(path,(json.dumps(dict(utc=datetime.now(UTC).isoformat(),sealed=data),
                                  indent=2,sort_keys=True,allow_nan=False)+"\n").encode())
    return digest(path)


def records(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def save(name,rows):
    stream = io.StringIO(newline="")
    out = csv.DictWriter(stream,fieldnames=rows[0].keys(),lineterminator="\n")
    out.writeheader()
    out.writerows(rows)
    preserve(HERE/name,stream.getvalue().encode())
    return dict(rows=len(rows),sha256=digest(HERE/name))


def freeze():
    need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode,"Use Python 3.12 -B")
    need(digest(SOURCE/"Source.json")==PIN,"Source seal")
    hashes = {}
    for data in (load(SOURCE/"Source.json")["sources"],load(SOURCE/"Code.json"),load(SOURCE/"Computed.json")):
        for name,h in data.items():
            need((SOURCE/name).resolve().is_relative_to(SOURCE) and digest(SOURCE/name)==h,"Input "+name)
            hashes["three_places/"+name] = h
    for file in ("three_places/Code.json","three_places/Computed.json","Study.md",
                 "teams/hold_extension/Protocol.md"):
        hashes[file] = digest(LAB/file)
    return lock("Freeze.json",dict(inputs=hashes,plan=digest(HERE/"Plan.md"),seal=digest(HERE/"seal.py")))


if __name__=="__main__":
    print(freeze())
