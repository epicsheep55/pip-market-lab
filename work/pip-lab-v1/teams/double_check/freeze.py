"""Evidence only. No discovery of other folders or downloads."""
from pathlib import Path
from datetime import datetime, UTC
from hashlib import sha256
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parent.parent
PINS = {
    "teams/growing_book/Receipt.json": "4af28dae7e7ad6082e0b84c80b9c5eef2b299c1bd26289fb8c8e47e5f76a87e5",
    "teams/skip_ceiling/Seal.json": "f69389282f891d38fccb99a1f51c23bbd32b453ddc1d26a01ff4af7259725f42",
    "teams/skip_ceiling/Bounds.json": "1cbaa465472634f58b0d3d28650688bc5a467cef17833cc52d89588eb4557a87",
    "teams/skip_ceiling/Receipt.json": "a8f87ea0c6fa15ab946ed2cca6b9f02494b5bcc3c33b0af1386038b7e7040a05",
}
GROWTH = ("Plan.md","Coverage.md","Computed.json","Accounts.json","Positions.csv","Calendars.json",
          "Choices.json","Controls.json","Reviews.csv","portfolio.py","Scores.csv")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(file):
    return sha256(file.read_bytes()).hexdigest()


def load(file):
    return json.loads(file.read_bytes())


def record(name, data, create):
    dest = HERE / name
    require(dest.parent == HERE and not dest.is_symlink(), "destination")
    binary = data if isinstance(data,bytes) else (json.dumps(data, indent=2, sort_keys=True, allow_nan=False)+"\n").encode()
    if create and not dest.exists():
        with dest.open("xb") as handle:
            handle.write(binary)
    require(dest.read_bytes() == binary, ("record mismatch", name))
    return sha(dest)


def lock(create=False):
    for path, pin in PINS.items():
        require(sha(LAB / path)==pin, path)
    bindings = load(LAB / "teams/skip_ceiling/Seal.json")["method"]["bindings"]
    files = load(LAB / "teams/growing_book/Receipt.json")["files"]
    inputs = {**PINS, **bindings, **{"teams/growing_book/"+key:files[key] for key in GROWTH}}
    for key, pin in inputs.items():
        require(sha(LAB / key)==pin, key)
    local = {k:sha(HERE / k) for k in ("Plan.md","Schema.md","freeze.py")}
    name = "Freeze.json"
    stamp = datetime.now(UTC).isoformat() if create and not (HERE / name).exists() else load(HERE / name)["utc"]
    return record(name, dict(utc=stamp, study="PIP-203", design=local, inputs=inputs), create)


if __name__ == "__main__":
    require(sys.argv[1:] in (["seal"],["verify"]), "seal or verify")
    print(lock(sys.argv[1]=="seal"))
