"""Reproduce all six offline checks. No saved PIP-608 observations are opened."""
from contextlib import redirect_stdout
from hashlib import sha256
from io import StringIO
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent


def canonical(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False)


def run():
    if not (sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and __debug__ and not sys.argv[1:]):
        raise SystemExit("Python 3.12 -B -I -S verify.py accepts no other arguments")
    pinned = json.loads((HERE / "Receipt.json").read_bytes())["files"]
    for name, sha in pinned.items():
        path = (HERE / name).resolve()
        assert path.is_relative_to(HERE) and sha256(path.read_bytes()).hexdigest() == sha, name
    checks = {
        "flow/check.py": "flow/Result.json",
        "quotes/verify.py": "quotes/Evidence.json",
        "cash/check.py": "cash/Checks.json",
        "critic/check.py": "critic/Probe.json",
        "critic/reviewer_check.py": "critic/ReviewCheck.json",
        "test_review.py": "critic/LeadRerun.json",
    }
    for code, evidence in checks.items():
        assert code in pinned and evidence in pinned
        output = StringIO()
        with redirect_stdout(output):
            runpy.run_path(str(HERE / code), run_name="__main__")
        expected = json.loads((HERE / evidence).read_bytes())
        if code == "flow/check.py":
            # Its own verifier compares the entire saved result byte for byte.
            assert output.getvalue().rstrip().endswith(pinned[evidence])
        else:
            if code == "test_review.py":
                expected = expected["rerun"]
            assert canonical(json.loads(output.getvalue())) == canonical(expected), code
        print("Matched", evidence)
    print(f"{len(pinned)} package files verified. Zero new market observations.")


if __name__ == "__main__":
    run()
