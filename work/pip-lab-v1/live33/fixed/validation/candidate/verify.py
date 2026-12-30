"""Check frozen lab versions in isolated Python 3.12 child processes."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys


HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
TESTS = ("publication.py", "overlap/verify.py", "critic/verify.py",
         "compare_check.py", "overlap/compare_check.py", "critic/compare_check.py",
         "comparison_check.py","release_check.py")
DEPENDENCIES = ("operator/study/prototype.py", "operator/study/candidate.py",
                "operator/study/compare.py", "operator/study/Plan.md",
                "operator/study/comparison.py","operator/study/release.py","operator/study/Registered.md",
                "operator/trial02.json", "evidence50/field/second.py",
                "evidence50/field/controls/adapter.py", "evidence50/protocol/accounting.py",
                "evidence50/protocol/controls/schedule.py", "execution/screen/public_safety.py",
                "opportunity/discovery/discover.py", "robustness/observations/public_observations.py",
                "routing/control/dispatcher.py", "dataset/field/collector.py")


def pins():
    files = [FIXED/file for file in DEPENDENCIES] + [HERE/file for file in TESTS]
    files.extend(path for path in HERE.glob("*/*") if path.suffix in (".json",".txt"))
    return {path.relative_to(FIXED).as_posix():sha256(path.read_bytes()).hexdigest()
            for path in files}


def child(name):
    p = subprocess.run([sys.executable, "-B", "-I", str(HERE/name)],
                       capture_output=True, text=True, timeout=90, check=False)
    if p.returncode:
        raise RuntimeError(f"Offline verifier failed in {name}\n{p.stderr[-1800:]}")
    return json.loads(p.stdout)


def compute():
    if not __debug__ or sys.version_info[:2] != (3,12):
        raise ValueError("Python 3.12 with assertions required")
    before = pins()
    outputs = {name:child(name) for name in TESTS}
    if before != pins():
        raise ValueError("Study source drifted during the checks")
    assert outputs["overlap/compare_check.py"]["sha256"] == before["operator/study/compare.py"]
    assert outputs["critic/compare_check.py"]["source"] == before["operator/study/compare.py"]
    assert outputs["comparison_check.py"]["timing"]["rollback"] == [False,True]
    assert outputs["release_check.py"]["timing"]["rollback"] == [False,False]
    assert outputs["release_check.py"]["source"] == before["operator/study/release.py"]
    for version, label in (("original","sale"), ("revision","alternating")):
        row = outputs["publication.py"][version][label]
        assert row["marked"] == [True,True] and row["final"] == [False,True]
        assert outputs["compare_check.py"][label]["marked"] == [False,True]
    return dict(inputs=before, evidence=outputs)


def verify():
    expected = json.loads((HERE/"Result.json").read_bytes())
    if pins() != expected["inputs"]:
        raise ValueError("A frozen input changed")
    if compute() != expected:
        raise ValueError("The replay differs from the saved receipt")
    owners = json.loads((HERE/"Owners.json").read_bytes())
    assert [o["id"] for o in owners] == ["validation","overlap","critic"]
    assert all(o["task"] and (HERE/o["file"]).is_file() for o in owners)
    release = expected["evidence"]["release_check.py"]
    return dict(offline=True, suites=len(TESTS), pinned_files=len(expected["inputs"]),
                release=release["source"][:12], timings=sum(release["timing"]["timings"].values()),
                publication=len(release["publication"]), labels=release["alignment"]["refusal_labels"])


if __name__=="__main__":
    print(verify())
