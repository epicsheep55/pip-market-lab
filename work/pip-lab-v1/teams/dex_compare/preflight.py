"""Create or reproduce a local source lock. The only replies used by tests are invented."""
from pathlib import Path
import re
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import visit as v


def run(name):
    return subprocess.run([sys.executable, "-B", "-I", "-S", str(v.HERE / name)],
                          cwd=v.HERE, timeout=45, check=True, capture_output=True)


def examine():
    files = v.inputs()
    leads, completed = v.sample()
    v.route(leads)
    v.require(completed <= v.now() and len(leads) == 20, "chronology")
    unit = run("tests.py")
    v.require(re.search(rb"Ran 21 tests ", unit.stderr) and unit.stderr.strip().endswith(b"OK")
              and not unit.stdout, "tests")
    independent = run("independent/challenge.py")
    result = v.parse(independent.stdout)
    saved = v.parse(v.read(v.HERE / "independent/Tests.json"))
    v.require(not independent.stderr and v.encode(result) == v.encode(saved)
              and result["scope"] == "synthetic_only" and result["disagreements"] == 0
              and result["responses_rejected"] == 16 and result["comparisons"] >= 925
              and result["tested_ranks"] == result["comparisons"] * 20
              and result["rejected_changes"] >= 70 and result["rejected_file_sets"] > 0
              and result["original_alias_false_positives"] == 40 and result["added_alias_cases"] == 80
              and result["scorer_sha256"] == files["compare.py"]
              and result["reviewer_sha256"] == files["independent/verify.py"]
              and result["challenge_sha256"] == files["independent/challenge.py"]
              and result["source_sha256"] == v.SOURCE, "independent")
    v.require(files == v.inputs(), "changed")
    print("offline checks", 21, "independent comparisons", result["comparisons"],
          "disagreements", result["disagreements"], "public requests", 0)
    return files


def main(args):
    v.runtime()
    if args == ["freeze"]:
        v.require(not v.used() and not (v.HERE / "Freeze.json").exists(), "claimed")
        inputs = examine()
        v.guard()
        pin = v.save("Freeze.json", dict(experiment="PIP-244", freeze_ms=v.now(),
                      source_sha256=v.SOURCE, clock_sha256=v.SEAL, inputs=inputs))
        v.frozen(pin)
        print("frozen", pin)
    elif len(args) == 2 and args[0] == "check":
        v.frozen(args[1])
        examine()
        v.frozen(args[1])
        print("matched", args[1])
    else:
        raise SystemExit("Expected freeze or check PIN")


if __name__ == "__main__":
    main(sys.argv[1:])
