"""Map a released operator manifest to the seven expected source pins. Offline only."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))

from datetime import datetime
import json
from record import (LAB, HERE, TICKERS, check, read, hash_of, verify_seal, encode, output,
                    require_version)
from replay import ARCHIVE,H,HEADER

VENUE = LAB/"venue_public"
INDEPENDENT = "b09d2d5d2b33727dc2d8a732abf30fb4e80b78cd1fffc776b323703ca9f3fb7e"
METHOD = "74cf709af87442445807f48d22afa39616401785db7a3d4ca411a454f4af6cb6"
SCOPE = "f3139ae4bfaaadafe54a1983d108fccc91857d0a9c37f904ecd7e4c1297e8e8d"


def derive(manifest_pin):
    verify_seal(METHOD)
    manifest_blob = read(VENUE/"Manifest.json")
    check(hash_of(manifest_blob) == manifest_pin, "Manifest pin")
    data = json.loads(manifest_blob)
    frozen = read(VENUE/"Freeze.json")
    check(hash_of(frozen) == data["seal"], "Archive seal")
    locks = json.loads(frozen)
    started = json.loads(read(VENUE/"Started.json"))
    check(started["seal"] == data["seal"] and locks["time"] <= started["time"], "Release chronology")
    sealed_at = int(datetime.fromisoformat(json.loads(read(HERE/"Seal.json"))["utc"]).timestamp()*1000)
    check(sealed_at <= locks["time"], "Study method postdates archive lock")
    for key,pin in (("Freeze.json",SCOPE),("Seal.json",METHOD),("independent/Seal.json",INDEPENDENT)):
        check(locks["protocols"]["teams/quantity_hold/"+key] == pin and
              hash_of(read(HERE/key)) == pin, "Protocol " + key)
    for name in ("collect.py","Plan.md","tests.py"):
        check(hash_of(read(VENUE/name)) == locks["files"][name], "Public collector " + name)
    check(set(data["files"]) == {s+".csv" for s in TICKERS} and
          set(data["missing"]) == set(TICKERS), "Expected seven markets")
    digest = {}
    expected = (ARCHIVE[1]-ARCHIVE[0])//H
    for s in TICKERS:
        key = s+".csv"
        blob = read(VENUE/key)
        check(hash_of(blob) == data["files"][key] and
              blob.startswith((",".join(HEADER)+"\n").encode("ascii")), "Input " + s)
        check(blob.count(b"\n")-1 + data["missing"][s] == expected,"Missing rows " + s)
        digest[s] = hash_of(blob)
    states = {}
    for key,pin in data["records"].items():
        record_blob = read(VENUE/"records"/key)
        check(hash_of(record_blob)==pin,"Page evidence " + key)
        record = json.loads(record_blob)
        check(record["sent"] >= started["time"] and record["received"] >= record["sent"],
              "Page chronology")
        states[key] = [record["state"],record["rows"]]
    check(len(states)==data["calls"],"Page count")
    return dict(manifest=manifest_pin, archive_lock=data["seal"], method=METHOD,
                independent=INDEPENDENT, sha256=digest, missing=data["missing"],
                stopped=data["stopped"], pages=states, mapper=hash_of(read(HERE/"source.py")))


if __name__ == "__main__":
    require_version()
    action,pin = sys.argv[1:]
    check(action in ("issue","repeat"), "Explicit stage required")
    result = derive(pin)
    print("Source.json",output("Source.json",encode(result),action=="issue"),
          "missing",result["missing"], "stopped",result["stopped"])
