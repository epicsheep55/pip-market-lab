"""Companion read-only v4 replay. The original v3 receipt is preserved."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
OPERATOR = HERE.parents[1]/"operator"/"sixty"


def need(ok):
    if not ok:
        raise AssertionError("v4 replay mismatch")


def digest(raw):
    return sha256(raw).hexdigest()


def replay():
    need(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and __debug__)
    v3 = (HERE/"Result.json").read_bytes()
    need(digest(v3) == "017a93d7ca6476a0cadf081cfb0d159b4316d21897792248936085b076937e34")
    baseline = json.loads(v3)
    need(all(digest((HERE/name).read_bytes()) == v for name,v in baseline["local_sha256"].items()))
    binding = digest((HERE/"release4.py").read_bytes())
    need(binding == "4a603d596ec972ed57b2c559114a7f1d717b59c626ec611ee8a129a915a54dc3")
    code = digest((OPERATOR/"v4.py").read_bytes())
    reg3 = run_path(str(HERE/"release.py"))["expected"]
    reg4 = run_path(str(HERE/"release4.py"))["expected"]
    need(reg4() == dict(reg3(),code=code))
    need(reg4(synthetic=True) == dict(reg4(),synthetic=True))
    audit = run_path(str(HERE/"audit.py"))["check"]
    results = {}
    for case, ref in baseline["synthetic3"].items():
        root = OPERATOR/"synthetic4"/case
        files = {f.name:f.read_bytes() for f in root.glob("*.json")}
        need(len(files) == ref["files"])
        hashes = {name:digest(raw) for name,raw in files.items()}
        value = audit(files, reg4(synthetic=True))
        need(value["ok"] and not value["seals_verified"] and value["sha256"] == hashes)
        need(value["complete"] == ref["complete"])
        for bad in (reg4(),reg3(synthetic=True)):
            mismatch = audit(files, bad)
            need(not mismatch["ok"] and mismatch["errors"] == ["chain_registration"])
        counts = {name:value["counts"][name] for name in ref["counts"]}
        if case == "reverse":
            need(counts == dict(assignments=1,price=1,entry=1,sale=1,pair_records=0,failures=1))
            a = json.loads(files["Observations.json"])["cycles"][0]["rows"][0]["attempt"]
            need(a["event"] == "sale_refused" and a["reason"] == "exit_malformed")
        else:
            need(counts == ref["counts"])
        results[case] = dict(complete=value["complete"], counts=counts, files=len(files),
                            manifest_sha256=digest(json.dumps(hashes,sort_keys=True,
                                                              separators=(",",":")).encode()))
    return dict(replay="synthetic only",independent_external_seals=False,
                v3_result_sha256=digest(v3), registration_sha256=binding,
                v4_producer_sha256=code, verifier_sha256=digest(Path(__file__).read_bytes()),
                synthetic4=results,wrong_version_and_unmarked_rejections=2*len(results))


def encode():
    return (json.dumps(replay(),sort_keys=True,indent=2)+"\n").encode("ascii")


if __name__ == "__main__":
    need((HERE/"Result4.json").read_bytes() == encode())
    print("PASS  v4 16 scenarios, 32 rejected registrations, v3 reviewer preserved")
