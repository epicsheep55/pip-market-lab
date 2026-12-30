"""Rerun the original independent adverse set on both hash-pinned symbolic models."""
import hashlib
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
PINS = {
    "../model.py": "8e57d8886c32197a81cbf79c7e3cfab22d52f9ae25449ffbb087356feee9a38d",
    "../model_v2.py": "c687650fd92703b4d1098167ec89232730390f48751ee4791ccff36bc8837785",
    "Original.json": "1fb947167565837e2a2a6fd7400bd47fa0ee26fd8352fb5014275379ee990b59",
    "challenge.py": "6758d2907f857f5a9a3e7c8141c5c7153e32a6ef79042cf6ba223c5f9caeb517",
    "Reviewed.py": "003eb159586c40e77b3e3f336f9956848f8ebd2af6d48d389d83cf01bd94e4d8",
}
if sys.version_info[:2] != (3, 12) or not __debug__ or sys.argv[1:] not in ([], ["--record"]):
    raise RuntimeError("Python 3.12 with assertions is required")
for name, expected in PINS.items():
    assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == expected, name
sys.path[:0] = [str(HERE), str(HERE.parent)]
import challenge


original = challenge.exercise("Original")
assert original == json.loads((HERE / "Original.json").read_bytes())
challenge.SOURCES["Reviewed"] = PINS["Reviewed.py"]
revision = challenge.exercise("Reviewed")
assert revision["negative_cases"] == original["negative_cases"] == 63
assert revision["refused"] == original["refused"] == 63
assert len(original["unexpected_specific_detail"]) == 14
assert revision["inconclusive"] == 63 and revision["unexpected_specific_detail"] == []
evidence = {"sha256": PINS, "original": original, "revised_via_adapter": revision}
content = (json.dumps(evidence, indent=2, sort_keys=True) + "\n").encode("ascii")
path = HERE / "Comparison.json"
if sys.argv[1:] == ["--record"]:
    with path.open("xb") as file:
        file.write(content)
assert path.read_bytes() == content
print("63 adverse cases per version. Unsupported detail 14 to 0. All refusals unchanged.")
print("Comparison SHA-256", hashlib.sha256(content).hexdigest())
