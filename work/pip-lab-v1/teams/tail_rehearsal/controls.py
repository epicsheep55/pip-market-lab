"""Fixed local byte digests for a four-event synthetic file test only."""
from hashlib import sha256
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PINS = {
    "teams/tail_rehearsal/Plan.md": "d8008458d3982a0baedb309e7b0045e9c53f00368a1704ae504e8ae0017f4281",
    "teams/tail_rehearsal/model.py": "4beec7be8a3984bc76c378fbff4d438c6e8459fe55681cb206dc93936949fe3e",
    "pool_proof/review/scratch/live/orders.py": "ebc9913aafb596002dd503f3ac0d75b8d39a1e9d609cc529cd43502b25be1dee",
    "pool_proof/review/scratch/live/book.py": "0d35292618d5a30d3de7cd9fa10b7f8e83935c589ce457b6f190cefecbab5d6b",
    "pool_proof/review/scratch/live/ledger.py": "183d12ddc129b1422b522b0f6968a01b484d8d4f9e16204ebb508ae1d695495e",
    "pool_proof/review/scratch/core/storage.py": "05aa5782f3628dc4530c3799d7a5dad59d0d677362c491d23f39671079b49948",
    "teams/review_reasons/pending_lab/confirmed.json": "2597710cf00b672c69b51e589d73a7ead284d5e305529e37a291957c2866bddc",
    "teams/review_reasons/pending_lab/challenge/confirm.json": "920bcc32431821f2081feb06d64cd2f0b192977602c39228339d02779b57927d",
}


def check(flag, label="synthetic assertion"):
    if not flag:
        raise ValueError(label)


def sha(data):
    return sha256(data).hexdigest()


def verify():
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
          and sys.version_info[:2] == (3, 12), "use isolated Python 3.12")
    for name, expected in PINS.items():
        p = LAB/name
        check(p.resolve() == p and p.is_file() and sha(p.read_bytes()) == expected,
              "pinned bytes differ: " + name)


def publish(name, data):
    verify()
    check(name in {"Original.json", "Results.json"} and sys.argv[1:] in ([], ["--save"]))
    content = (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")
    f = HERE/name
    check(f.resolve() == f)
    if not f.exists() and sys.argv[1:] == ["--save"]:
        with f.open("xb") as out:
            out.write(content)
    check(f.is_file() and content == f.read_bytes(), "missing or changed baseline")
    print(name, sha(content), data["summary"])
