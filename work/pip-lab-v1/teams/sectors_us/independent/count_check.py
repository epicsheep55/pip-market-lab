"""Count invalid-container attempts at the actual function boundary."""
from pathlib import Path
import hashlib
import sys
import json
import unittest.mock
import subprocess

HERE = Path(__file__).resolve().parent
SHA = "3d1adf9283fed635a68ffdcbbc8bba52212da88b760c0e92248142410c00a96e"
if hashlib.sha256((HERE / "Seal.json").read_bytes()).hexdigest() != SHA:
    raise ValueError("unexpected independent seal")
subprocess.run([sys.executable, "-B", "-I", "-S", str(HERE / "check.py")], check=True, timeout=50)
sys.path.insert(0, str(HERE))
import challenge

cases = {}
for name, expected in (("test_invalid_type", 13), ("test_each_observation", 1287)):
    c = challenge.Challenge(name)
    with unittest.mock.patch.object(challenge.rule, "weights", wraps=challenge.rule.weights) as called:
        getattr(c, name)()
        cases[name] = called.call_count
        if cases[name] != expected:
            raise ValueError("unexpected count")
print(json.dumps(cases, sort_keys=True))
