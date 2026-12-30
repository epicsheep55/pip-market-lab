"""Pin this method and synthetic challenges before comparing either implementation."""
from pathlib import Path
import hashlib
import datetime
import json
import sys

HERE = Path(__file__).resolve().parent
FILES = ("Challenge.md", "rule.py", "tests.py", "seal.py", "../../../multi_asset/Interface.md")


def digest():
    return {name: hashlib.sha256((HERE/name).read_bytes()).hexdigest() for name in FILES}


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and
            sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("Use Python 3.12 -B -I -S")
    path = HERE / "Seal.json"
    if sys.argv[1:] == ["create"]:
        doc = {"task": "PIP-227", "role": "independent", "timeUTC": datetime.datetime.now(datetime.UTC).isoformat(),
               "pins": digest()}
        with path.open("xb") as f:
            f.write((json.dumps(doc, sort_keys=True, indent=2) + "\n").encode())
    elif sys.argv[1:] != ["check"]:
        raise RuntimeError("Use create or check")
    raw = path.read_bytes()
    if json.loads(raw)["pins"] != digest():
        raise ValueError("file changed")
    print(hashlib.sha256(raw).hexdigest())
