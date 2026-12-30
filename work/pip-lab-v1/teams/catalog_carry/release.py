"""PIP-286. Seal before the second scheduled slot. Read only verified final local evidence."""
from datetime import datetime, UTC
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
PRECOMMIT = "b63afeba8e039b40e64834f9aa1030df128585c99bdfe2e2926d1c5729ae5531"
DEADLINE = datetime(2026,12,29,2,40,tzinfo=UTC)
ATTR = "Data provided by [CoinLore](https://www.coinlore.com/)"
OUTPUTS = ("Results.json","Ledger.json","Agreement.json","Report.md","Receipt.json")
BASE = {"Plan.md","Precommit.json","accounts.py","reporting.py","release.py","test_accounts.py",
        "test_release.py","README.md","gate/source.py","gate/Pins.json","gate/README.md",
        "independent/Review.md","independent/rebuild.py","independent/deletions.py",
        "independent/challenge.py","independent/fixtures.py","independent/Synthetic.json"}


def require(test, reason):
    if not test:
        raise ValueError(reason)


def digest(b):
    return sha256(b).hexdigest()


def encode(x):
    return (json.dumps(x,sort_keys=True,indent=2,allow_nan=False,ensure_ascii=True)+"\n").encode("ascii")


def safe_path(root,name):
    p = root / name
    require(p.resolve() == p and p.is_relative_to(root), "path failed")
    return p


def publish(root,files):
    """Create once. Verify existing bytes for every file before extending an interrupted set."""
    for name,b in files.items():
        path = safe_path(root,name)
        if path.exists():
            require(path.is_file() and path.read_bytes() == b, "different recorded bytes")
    for name,b in files.items():
        path = safe_path(root,name)
        if not path.exists():
            with path.open("xb") as f:
                f.write(b)
                f.flush()
                os.fsync(f.fileno())
        require(path.read_bytes() == b, "write verification")


def precommit():
    receipt = safe_path(HERE,"Precommit.json").read_bytes()
    require(digest(receipt) == PRECOMMIT, "precommit changed")
    data = json.loads(receipt)
    require(digest(safe_path(HERE,"Plan.md").read_bytes()) == data["plan"], "plan changed")
    return data


def inventory():
    paths = {p.relative_to(HERE).as_posix() for p in HERE.rglob("*") if p.is_file()}
    return paths - {"Seal.json",*OUTPUTS}


def pins(paths):
    return {p:digest(safe_path(HERE,p).read_bytes()) for p in sorted(paths)}


def seal():
    current = datetime.now(UTC)
    locked = precommit()
    require(datetime.fromisoformat(locked["utc"]) <= current < DEADLINE, "pre-pair deadline")
    require(not any((HERE/name).exists() for name in ("Seal.json",*OUTPUTS)), "already sealed")
    paths = inventory()
    require(BASE <= paths, "missing research files")
    obj = dict(study="PIP-286",utc=current.isoformat(),precommit=PRECOMMIT,
               files=pins(paths),observed_pairs=0,attribution=ATTR)
    blob = encode(obj)
    publish(HERE,{"Seal.json":blob})
    return digest(blob)


def verify(expected):
    require(re.fullmatch("[a-f0-9]{64}",expected),"seal SHA-256")
    blob = safe_path(HERE,"Seal.json").read_bytes()
    require(digest(blob) == expected,"operator seal mismatch")
    lock = json.loads(blob)
    frozen = precommit()
    require(encode(lock)==blob and lock["precommit"] == PRECOMMIT and lock["observed_pairs"] == 0
            and lock["study"]=="PIP-286" and lock["attribution"] == ATTR, "seal fields")
    require(datetime.fromisoformat(frozen["utc"]) <= datetime.fromisoformat(lock["utc"]) < DEADLINE,
            "pre-pair order")
    require(BASE <= lock["files"].keys() and lock["files"] == pins(lock["files"]),"method changed")
    require(not any(x.endswith((".py",".pyc",".pyd")) for x in inventory()-lock["files"].keys()),
            "unexpected executable")


def compare_coverage(h,study):
    original = h["original"]
    total = 0
    for arm,c in study["coverage"].items():
        source = original["summary"][arm]
        require((c["selected_cells"],c["priced"],11) == (source["slots"],source["matched"],source["periods"]),
                "original coverage")
        for step in c["legs"]:
            pair = original["pairs"][step["start"]+"-"+step["stop"]][arm]
            legs = {x["id"]:("priced" if x["status"]=="matched" else x["status"]) for x in pair["legs"]}
            require(step["exits"]==legs and len(legs)==pair["slots"], "adjacent coverage")
            total += 1
        for cases in study["summary"][arm].values():
            complete = cases["carry"]["state"]=="complete"
            require(complete == (source["complete_sequence"]["net20"] is not None), "sequence completeness")
            require(complete == (cases["reset"]["state"]=="complete"), "active paths differ in coverage")
    require(total==33,"all intervals")
    return total


def outputs(h,stamp):
    import accounts
    from independent import rebuild, deletions
    import reporting
    study = accounts.study(h)
    agreement = dict(primary=rebuild.check(h,study["summary"]),
                     deletion=deletions.check_deletions(h,study["effects"]),
                     adjacent_checks=compare_coverage(h,study),attribution=ATTR,
                     head=h["head"],seal=stamp)
    require(agreement["primary"]["verdict"]==agreement["deletion"]["verdict"]=="agree"
            and agreement["primary"]["accounts"]==30, "independent disagreement")
    details = study.pop("ledgers")
    metadata = dict(study="PIP-286",attribution=ATTR,head=h["head"],schedule=h["schedule"],
                    seal=stamp,source_final=h["source_hashes"]["Final.json"],
                    scope="Offline illustrations. No executable prices, fills or monthly income evidence.")
    result = dict(**metadata, **study, cash=dict(start="3100.000000",end="3100.000000",net="0.000000"),
                  verdict=reporting.primary(study))
    files = {"Results.json":encode(result),
             "Ledger.json":encode(dict(**metadata,ledgers=details,
                    note="Rational units, rounded USD. A prefix ending in failure never supplies a full result.")),
             "Agreement.json":encode(agreement),"Report.md":reporting.report(study,agreement).encode("utf-8")}
    files["Receipt.json"] = encode(dict(**metadata,precommit=PRECOMMIT,source_hashes=h["source_hashes"],
                                       outputs={k:digest(v) for k,v in files.items()}))
    require(tuple(files)==OUTPUTS, "artifact set")
    return files


def main(args):
    require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
            and sys.version_info[:2]==(3,12), "use Python 3.12 -B -I -S")
    print(ATTR)
    if args == ["seal"]:
        stamp = seal()
        verify(stamp)
        print("sealed",stamp)
        return
    require((len(args)==2 and args[0]=="check") or (len(args)==4 and args[0]=="final"),
            "check SEAL or final SEAL ORIGINAL_HEAD ORIGINAL_FINAL")
    stamp = args[1]
    verify(stamp)
    if args[0]=="check":
        print("verified",stamp,"no observations read")
        return
    sys.path.insert(0,str(HERE))
    from gate import source
    h = source.load_final(args[2],args[3])
    files = outputs(h,stamp)
    verify(stamp)
    publish(HERE,files)
    print(json.loads(files["Results.json"])["verdict"])
    print("independent agreement verified, receipt",digest(files["Receipt.json"]))


if __name__=="__main__":
    try:
        main(sys.argv[1:])
    except (ValueError, OSError, KeyError, TypeError) as exc:
        reason = str(exc) if type(exc) is ValueError or type(exc).__name__=="Invalid" else type(exc).__name__
        raise SystemExit("Offline study stopped. " + reason) from None
