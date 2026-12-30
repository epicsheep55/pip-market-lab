"""Read-only PIP-461 response-age comparison. Requires Python 3.12 with assertions."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE=Path(__file__).resolve().parent


def digest(file):
    return sha256((HERE/file).read_bytes()).hexdigest()


def build():
    if not __debug__ or sys.version_info[:2] != (3,12) or not sys.dont_write_bytecode:
        raise RuntimeError("Use Python 3.12 -B -I -S")
    assert digest("tests/test_response_age.py") == "87ddc51cd1f0b688ee44a8c33546eaf05b0da84d6d4d93539de42b286704e0b8"
    assert digest("Initial-test_response_age.py.txt") == "a3d14cf65bc60421afe4a94ca284a628860ae458645e0be9fbd5aef345535c77"
    old=(HERE/"Initial-test_response_age.py.txt").read_bytes()
    corrected=old.replace(b"formatdate(NOW, usegmt=False)", b'formatdate(NOW, usegmt=True).replace("GMT", "+0000")')
    assert corrected == (HERE/"tests/test_response_age.py").read_bytes()
    files = sorted([p for p in HERE.rglob("*.py") if p.is_file()])
    sources = {f.relative_to(HERE).as_posix():digest(f) for f in files}
    for name in ("Proposed.diff","Initial-test_response_age.py.txt","Original-Result.json.txt","Original-verify.py.txt"):
        sources[name]=digest(name)

    def local(name):
        return runpy.run_path(str(HERE/(name+".py")))["check"]()

    scope = local("stop_gap/scope")
    paths = local("stop_gap/audit")
    challenge = local("critic/audit")
    assert scope["candidate"] == challenge["candidate_sha256"] == sources["data/market_checks.py"]
    assert scope["baseline"] == paths["market_pin"] == challenge["staged_sha256"]
    assert len(paths["sites"]) == challenge["supported_profiles"] == 6
    assert challenge["cases"] == sum(challenge["outcomes"].values()) == 354
    assert challenge["recovered_holds"] == 0
    tests=local("suite")
    assert tests["originally_failing_conditions"] == 15 and tests["candidate_failures"] == 0
    return dict(task="PIP-461", revision="Public message age at EOF", scope=scope, paths=paths,
                transport=challenge, suite=tests, propagation=local("stop_gap/propagation"),
                pairs=local("critic/pair"), pins=sources, external_calls=0, live_authority=False,
                trade_credit=0, applied=False)


def verify():
    record=json.loads((HERE/"Result.json").read_bytes())
    result=build()
    assert json.dumps(result,sort_keys=True)==json.dumps(record,sort_keys=True)
    return result


if __name__=="__main__":
    result=verify()
    print(json.dumps(dict(task=result["task"],scope=result["scope"]["changed_function"],
                          results=result["transport"]["outcomes"],suite=result["suite"])))
