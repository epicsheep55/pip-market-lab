"""Offline recheck of the sealed collector dependency and synthetic companion controls."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys

HERE=Path(__file__).resolve().parent


def need(ok):
    if not ok:
        raise AssertionError("companion proof drift")


def result():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated and sys.dont_write_bytecode)
    need(sha256((HERE.parent/"field/collector.py").read_bytes()).hexdigest()==
         "205554d8b1538b3b3ed04e3223f2405e601b4da931e1e3fc36490b48af1c8b7e")
    need(sha256((HERE.parents[1]/"evidence50/field/Input.md").read_bytes()).hexdigest()==
         "df043901da583a5d554d22694fd082801c707935f41c1fa702aa0e99583e32c2")
    owners=json.loads((HERE/"Owners.json").read_bytes())
    need([p["id"] for p in owners]==["dataset","coverage","critic"])
    need(all(set(p)=={"id","file","task"} and (HERE/p["file"]).is_file() for p in owners))
    fn=run_path(str(HERE/"audit.py"))["check"]
    tests={group:run_path(str(HERE/group/"check.py"))["check"](fn) for group in ("lead","coverage","critic")}
    need(tests["lead"]["rejected_changes"]==43 and tests["coverage"]["rejected_mutations"]==37 and
         tests["critic"]["legacy_errors_rejected"]==5)
    return dict(audit_sha256=sha256((HERE/"audit.py").read_bytes()).hexdigest(),
                synthetic_only=True,transport_calls=0,decision_authority=False,**tests)


def encode():
    return (json.dumps(result(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def verify():
    raw=(HERE/"Result.json").read_bytes()
    need(raw==encode())
    return dict(verified=True,audit_sha256=json.loads(raw)["audit_sha256"],result_sha256=sha256(raw).hexdigest())


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
