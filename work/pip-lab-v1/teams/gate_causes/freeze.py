"""Freeze source text hashes once. No period files or records are needed."""
from pathlib import Path
import importlib.util
import json
import time

here = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("gate_freeze", here / "classifier.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
design = c.manifest()
c.check(design["sources"]["work/pip-lab-v1/visits/review.py"] == c.REVIEW_SHA)
body = json.dumps(dict(at=time.time(), design=design), sort_keys=True, separators=(",", ":")).encode() + b"\n"
with (here / "Frozen.json").open("xb") as handle:
    handle.write(body)
