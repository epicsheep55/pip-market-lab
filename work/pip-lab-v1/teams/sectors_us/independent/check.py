"""Read-only verifier, plus an explicit one-time local seal command."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
NAMES = ("Plan.md", "rule.py", "Tests.md", "challenge.py", "check.py", "../../../multi_asset/Interface.md")


def main(command):
    if sys.version_info[:2] != (3,12) or not __debug__:
        raise RuntimeError("Python 3.12 required")
    if command not in ([], ["seal"]):
        raise ValueError("use no arguments for a repeat")
    seal = HERE / "Seal.json"
    paths = {k: (HERE / k).resolve(strict=True) for k in NAMES}
    raw = {k: v.read_bytes() for k,v in paths.items()}
    hashes = {k: hashlib.sha256(v).hexdigest() for k,v in raw.items()}
    if len(raw["rule.py"].splitlines()) >= 150:
        raise ValueError("line limit exceeded")
    if not command:
        before = json.loads(seal.read_bytes())
        if before["files"] != hashes:
            raise ValueError("source change")
    out = subprocess.run([sys.executable, "-B", "-I", "-S", str(HERE / "challenge.py")],
                         capture_output=True, check=True, timeout=45)
    if out.stderr or any(v.read_bytes() != raw[k] for k,v in paths.items()):
        raise ValueError("unexpected output or changed files")
    summary = json.loads(out.stdout)
    if summary != dict(seed=228, rational_comparisons=1500, passed=14,
                       invalid_price_checks=1287, failures=0, skipped=0):
        raise ValueError("challenge changed")
    stage = datetime.datetime.now(datetime.timezone.utc).isoformat() if command else before["sealed"]
    data = dict(task="PIP-228", files=hashes, sealed=stage, evidence="synthetic only",
                implementation="sector_crosscheck", summary=summary)
    block = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
    if command:
        with seal.open("xb") as stream:
            stream.write(block)
    if seal.read_bytes() != block:
        raise ValueError("seal mismatch")
    print("Seal.json", hashlib.sha256(block).hexdigest(), "rule.py", hashes["rule.py"])


if __name__ == "__main__":
    main(sys.argv[1:])
