"""PIP-171 read-only source verification and one-time seal."""
from datetime import UTC, datetime
from pathlib import Path
from hashlib import sha256
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
BTC = LAB / "teams/replication20/common_clock"
EXT = LAB / "teams/hold_extension"


def check(condition, detail):
    if not condition:
        raise ValueError(detail)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def write_verified(path, blob):
    if path.exists():
        check(path.read_bytes() == blob, "Preserved prior output differs " + str(path))
    else:
        with path.open("xb") as out:
            out.write(blob)


def seal(path, data):
    if path.exists():
        check(read(path)["sealed"] == data, f"Changed evidence at {path}")
    else:
        stamp = dict(utc=datetime.now(UTC).isoformat(), sealed=data)
        write_verified(path, (json.dumps(stamp, indent=2, sort_keys=True)+"\n").encode())


def freeze():
    check(sys.version_info[:2] == (3,12) and sys.dont_write_bytecode, "Use Python 3.12 -B")
    sources = [BTC/"Receipt.json", BTC.parent/"Plan.md", EXT/"Protocol.md",
               EXT/"receipt.json", EXT/"plan.json", EXT/"score.py"]
    for path, expected in [
        *((BTC/name, read(BTC/"Receipt.json")["files"][name])
          for name in ("Trades.csv","Daily.csv","replay.py")),
        *((EXT/name, read(EXT/"receipt.json")["sealed"]["files"][name]["sha256"])
          for name in ("trades.csv","cases.csv","passive.csv")),
        *((LAB/name, h) for name,h in read(EXT/"plan.json")["sealed"]["inputs_relative_to_lab"].items()
          if name.startswith("inputs/") and name.endswith((".bin",".json"))),
    ]:
        check(digest(path) == expected, "Broken upstream seal " + str(path))
        sources.append(path)
    check(digest(EXT/"Protocol.md") == read(EXT/"plan.json")["sealed"]["design"], "protocol")
    sources.append(EXT/"code.json")
    check(digest(EXT/"code.json") == read(EXT/"receipt.json")["sealed"]["source_seal"], "PIP-45")
    for key, name in (("plan","plan.json"),("score","score.py")):
        check(digest(EXT/name) == read(EXT/"code.json")["sealed"][key], name)
    seal(HERE/"Freeze.json", dict(plan=digest(HERE/"Plan.md"), script=digest(HERE/"freeze.py"),
         inputs={p.relative_to(LAB).as_posix(): digest(p) for p in sources}))


if __name__ == "__main__":
    freeze()
    print("PIP-171 scope and upstream releases verified.")
