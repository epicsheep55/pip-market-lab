"""Reconcile the fixed dashboard export and two independently written verification paths."""
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
RELEASE = HERE / "Release.json"
FILES = ("Inputs.json", "Panel.json", "Plan.md", "README.md", "build.py", "release.py", "test.py",
         "draft01/Panel.json", "draft01/build.py", "draft01/Inputs.json", "independent/Review.md",
         "independent/verify.py", "independent/SourceHashes.json", "independent/Agreement.json")


def check(ok, why):
    if not ok:
        raise ValueError(why)


def hashes():
    return {name: sha256((HERE/name).read_bytes()).hexdigest() for name in FILES}


def run(name):
    return subprocess.run([sys.executable, "-B", "-I", "-S", str(HERE/name)],
                          capture_output=True, check=True, timeout=120, text=True)


def links():
    count = 0
    for name in ("Plan.md", "README.md", "independent/Review.md"):
        doc = HERE/name
        for part in re.findall(r"\[[^\]\n]*\]\((.*?)\)", doc.read_text(encoding="utf-8")):
            p = (doc.parent / part).resolve()
            check(p.is_relative_to(HERE.parents[1]) and (p.exists() or p == RELEASE), "Check local link " + part)
            count += 1
    return count


def main():
    check(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and
          sys.dont_write_bytecode and __debug__, "Use Python 3.12 -B -I -S")
    check(sys.argv[1:] in ([], ["--record"]), "No options or --record for the first receipt")
    pins = hashes()
    if RELEASE.exists():
        check(json.loads(RELEASE.read_bytes())["sha256"] == pins, "Release files differ")
    else:
        check(sys.argv[1:], "Missing release receipt")
    panel = json.loads((HERE/"Panel.json").read_bytes())["studies"]
    cases = [s for g in panel for s in g["series"]]
    counts = [len(panel), len(cases), sum(len(s["values"]) for s in cases)]
    check(counts == [7,62,6696], "Unexpected coverage")
    check(pins["Panel.json"] in run("build.py").stdout, "Build did not reproduce")
    tests = run("test.py")
    check("Ran 12 tests" in tests.stderr and tests.stderr.strip().endswith("OK"), "Test suite failed")
    result = json.loads(run("independent/verify.py").stdout)
    check(result == json.loads((HERE/"independent/Agreement.json").read_bytes()), "Independent results differ")
    check(result["panel"] == pins["Panel.json"] and result["checks"]["mutations_rejected"] == 18,
          "Independent review incomplete")
    receipt = {
        "study": "PIP-242", "as_of_utc": "2026-12-29", "lead": "chart_data", "reviewer": "panel_audit",
        "python": "3.12 -B -I -S", "studies": counts[0], "series": counts[1], "month_ends": counts[2],
        "independent": result["checks"], "lead_test_groups": 12, "links": links(), "sha256": pins,
    }
    check(hashes() == pins, "Files changed during review")
    raw = (json.dumps(receipt, sort_keys=True, indent=2)+"\n").encode("ascii")
    if not RELEASE.exists() and sys.argv[1:]:
        with RELEASE.open("xb") as f:
            f.write(raw)
    check(RELEASE.read_bytes() == raw, "Release receipt differs")
    print("PASS", *counts, receipt["links"], "local links", pins["Panel.json"])


if __name__ == "__main__":
    main()
