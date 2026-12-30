"""Repeat checks offline using only local challenge code and the frozen protocol."""
import sys
from pathlib import Path
import hashlib
import json
import io
import unittest
import contextlib
import datetime

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import challenge

def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def run():
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise ValueError("use Python 3.12 -B -I -S")
    tests = unittest.defaultTestLoader.loadTestsFromModule(challenge)
    names = [t.id() for suite in tests for t in suite]
    stream = io.StringIO()
    with contextlib.redirect_stderr(stream):
        result = unittest.TextTestRunner().run(tests)
    if not result.wasSuccessful() or result.testsRun != len(names) or result.skipped:
        raise RuntimeError(stream.getvalue())
    files = ["Sources.md","Challenge.md","challenge.py","audit.py","rules.py","../Protocol.md"]
    obj = dict(primary_market_calls=0, purpose="Synthetic, isolated independent checks", passed=result.testsRun,
               tests=names, files={f:digest(HERE/f) for f in files})
    receipt = HERE/"Seal.json"
    if sys.argv[1:] == ["seal"]:
        stamp = datetime.datetime.now(datetime.UTC).isoformat()
        with receipt.open("xb") as out:
            out.write((json.dumps(dict(obj,created=stamp),sort_keys=True,separators=(",",":"))+"\n").encode("ascii"))
    elif sys.argv[1:] != ["check"]:
        raise ValueError("seal or check")
    check = json.loads(receipt.read_bytes())
    check.pop("created")
    if obj != check:
        raise RuntimeError("different inputs")
    print(result.testsRun, digest(receipt))

if __name__ == "__main__":
    run()
