"""Read already sealed cents-only records. No runtime or price-data dependency."""
from hashlib import sha256
import json
from pathlib import Path

FRACTIONS = Path(__file__).resolve().parents[2]/"fractional"
PINS = {
    "Plan.md": "812302579a67f4308df5c3b632fea1545d479f11bb3a35909535ec93bd7abf15",
    "Result.json": "caf324ad3ffd5b8601f12a90715956f17c679a7b3286c0e284302ed89b1cd43d",
    "critic/Independent.json": "50e0871615de9c4efb3c4cb6c1aa0dead446170aabb8e662be91f1970f0de8eb",
    "critic/Check.json": "468b3915dd458f174663f832e49747ce825b42b54103684c58bb630072dc16be",
}


def read():
    files = {}
    for name, pin in PINS.items():
        data = (FRACTIONS/name).read_bytes()
        if sha256(data).hexdigest() != pin:
            raise ValueError(name)
        if name.endswith(".json"):
            files[name] = json.loads(data)
    if files["critic/Check.json"]["independent_sha256"] != PINS["critic/Independent.json"]:
        raise ValueError("independent receipt")
    return files["critic/Independent.json"]["cases"], files["Result.json"]["cases"]
