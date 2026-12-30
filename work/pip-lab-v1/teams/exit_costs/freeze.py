"""Pin only named public text and historical research. No application imports."""
from hashlib import sha256
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
APP = ROOT / "outputs" / "crypto_consensus"
paths = [
    HERE / "Plan.md", HERE / "freeze.py",
    HERE.parent / "fee_tests" / "README.md", HERE.parent / "onchain" / "README.md",
    HERE.parent / "review_reasons" / "pending_lab" / "README.md",
    ROOT / "outputs" / "Pip-Leap" / "Costs" / "Notes.md",
    HERE.parents[1] / "controls" / "amounts.json",
]
paths.extend(APP / (name + ".py") for name in (
    "core/models", "core/limits", "agents/trade", "agents/proof", "live/exchange",
    "live/admission", "live/routes", "live/preflight", "live/book", "live/orders", "live/session"))


def manifest():
    proof = {}
    for path in paths:
        if path.absolute() != path.resolve():
            raise ValueError("Unexpected source path")
        proof[path.relative_to(ROOT).as_posix()] = sha256(path.read_bytes()).hexdigest()
    return proof


if __name__ == "__main__":
    print(json.dumps(manifest(), indent=2))
