"""Re-run the fixed benchmark using the one-pass implementation.

Every first-pass total, shortlist digest, disposition count and coverage series
must match the original. Timings are descriptive measurements of one host.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import json
import time
from unittest.mock import patch
import reserved_bench as reference
from benchmark import checksum, encode, require, HERE, write
from one_pass import reserve

SEAL=HERE/"SharedSeal.json"
OUTPUT=HERE/"Shared.json"
BASE="891bfa47dbd1b1362c6c3f966abf5acbb3ed18d6f4a7e1ce405a498a109519f6"


def pins():
    old=reference.OUTPUT.read_bytes()
    require(checksum(old)==BASE,"prior exercise changed")
    reference.verify(json.loads(old)["seal"])
    return {**reference.dependencies(), **{name:checksum((HERE/name).read_bytes()) for name in
            ("Shared.md","one_pass.py","shared_bench.py","Reserved.json","ReservedSeal.json")}}


def check(pin):
    raw=SEAL.read_bytes()
    require(checksum(raw)==pin and json.loads(raw)["files"]==pins(),"new method drift")


def comparable(exercise):
    return (exercise["coverage"],
            [{k:v for k,v in record.items() if k not in ("initial_ns","samples_ns","summary_ns")}
             for record in exercise["records"]])


def run(pin,prior=None):
    check(pin)
    origin=json.loads(reference.OUTPUT.read_bytes())
    # Substitute only this test's function in the current isolated process.
    with patch.object(reference,"reserve",reserve):
        actual=reference.exercise(origin["seal"],prior)
    require(comparable(origin)==comparable(actual),"strategy drift")
    actual["shared_seal"]=pin
    check(pin)
    return actual


if __name__=="__main__":
    require(__debug__ and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.version_info[:2]==(3,12),"Python 3.12 -B -I -S")
    args=sys.argv[1:]
    if args==["seal"]:
        print("seal",write(SEAL,dict(at_ns=time.time_ns(),files=pins())))
    elif len(args)==2 and args[0]=="run":
        require(not OUTPUT.exists(),"result retained")
        print("receipt",write(OUTPUT,run(args[1])))
    elif len(args)==2 and args[0]=="check":
        raw=OUTPUT.read_bytes()
        require(checksum(raw)==args[1],"receipt")
        saved=json.loads(raw)
        require(raw==encode(run(saved["shared_seal"],saved)),"reconstruction")
        print("verified")
    else:
        raise SystemExit("seal | run <seal> | check <receipt>")
