"""PIP-215. Local records, pinned methods and inputs, deterministic checks."""
from __future__ import annotations
import csv
from datetime import UTC, datetime
from decimal import Decimal
from hashlib import sha256
import io
import json
from pathlib import Path
import platform
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
SNAP = HERE.parent / "spot_fit_213"
TICKERS = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
SCOPE = (HERE/"Plan.md", HERE/"Schema.md", HERE/"record.py", LAB/"engine/rules.py",
         LAB/"engine/tape.py", HERE.parent/"net_hold/Plan.md", HERE.parent/"net_hold/README.md",
         SNAP/"Plan.md", SNAP/"Clarification.md", SNAP/"kucoin_rules.json", SNAP/"kucoin_quotes.json")
CALC = ("replay.py", "score.py", "test_replay.py", "Tests.json")


def check(ok, why):
    if not ok:
        raise ValueError(why)


def require_version():
    check(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Use Python 3.12 -B")


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def dec(v):
    if isinstance(v, Decimal):
        if not v:
            return "0"
        raw = format(v, "f")
        return raw.rstrip("0").rstrip(".") if "." in raw else raw
    raise TypeError(type(v).__name__)


def encode(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                       allow_nan=False, default=dec)+"\n").encode("ascii")


def table(fields, rows):
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(fields)
    for row in rows:
        writer.writerow(dec(x) if isinstance(x, Decimal) else x for x in row)
    return out.getvalue().encode("ascii")


def read(p, allow_empty=False):
    check(p.resolve() == p and p.is_relative_to(LAB) and p.is_file() and
          (0 if allow_empty else 1) <= p.stat().st_size <= 100_000_000, "File " + p.name)
    return p.read_bytes()


def hash_of(blob):
    return sha256(blob).hexdigest()


def pins(paths):
    return {p.relative_to(LAB).as_posix():hash_of(read(p)) for p in paths}


def bundle(names):
    return {n:hash_of(read(HERE/n)) for n in names}


def output(name, blob, issue=False):
    p = HERE/name
    check(p.parent == HERE and p.resolve() == p and not p.is_symlink(), "Destination " + name)
    if issue and not p.exists():
        with p.open("xb") as f:
            f.write(blob)
    check(read(p) == blob, "Changed output " + name)
    return hash_of(blob)


def save(name, obj):
    check(not (HERE/name).exists(), "Already issued " + name)
    receipt = dict(utc=now(), python=platform.python_version(), **obj)
    fingerprint = output(name, encode(receipt), True)
    print(name, fingerprint)
    return fingerprint


def verify_scope(pin):
    b = read(HERE/"Freeze.json")
    check(hash_of(b) == pin and json.loads(b)["inputs"] == pins(SCOPE), "Scope digest changed")
    return pin


def verify_seal(pin):
    b = read(HERE/"Seal.json")
    check(hash_of(b) == pin, "Method digest changed")
    m = json.loads(b)
    verify_scope(m["freeze"])
    check(m["inputs"] == bundle(CALC), "Method changed")
    return pin


if __name__ == "__main__":
    require_version()
    match sys.argv[1:]:
        case ["freeze"]:
            save("Freeze.json", dict(inputs=pins(SCOPE)))
        case ["seal", pin]:
            save("Seal.json", dict(freeze=verify_scope(pin), inputs=bundle(CALC)))
        case ["verify", pin]:
            print("Verified", verify_seal(pin))
        case _:
            raise SystemExit("record.py freeze | seal FREEZE_HASH | verify SEAL_HASH")
