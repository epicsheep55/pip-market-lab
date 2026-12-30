"""PIP-209 local integrity records. All writes are confined to this study."""
from __future__ import annotations

import hashlib
import json
import platform
import sys
from datetime import UTC, datetime
from pathlib import Path

TEAM = Path(__file__).resolve().parent
LAB = TEAM.parents[1]
HERE = TEAM.relative_to(LAB).as_posix()
SYMS = ("BNBUSDT", "BTCUSDT", "ETHUSDT", "SOLUSDT", "TAOUSDT", "XRPUSDT", "ZECUSDT")
LATE = tuple(f"2026-{m:02d}" for m in range(8, 12))
PINS = {
    "protocol.json": "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0",
    "run01/receipt.json": "d5e7d8f6793c9f71eac59b0130fbcf4d0d7358e586eba313e6b80024fac3e26e",
    "later_archive/Manifest.json": "d3bf659e2ffd8cfc24c7777da16c094f2b2f361e4b2ae84b907abe9a39130ed6",
    "teams/later_prices/Receipt.json": "2c47b01df465b4a07ba00f9877d59919059ba9e21db4ab5a3fb4fd3ccd147c42",
}
CODE = ("record.py", "data.py", "study.py", "tests.py", "score.py")


def require(condition, why):
    if not condition:
        raise ValueError(why)


def instant():
    return datetime.now(UTC).isoformat(timespec="seconds")


def digest(blob):
    return hashlib.sha256(blob).hexdigest()


def serial(v):
    return (json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                       allow_nan=False) + "\n").encode("ascii")


def raw(p, limit=50_000_000):
    require(p.resolve() == p and p.is_relative_to(LAB) and p.is_file()
            and 0 < p.stat().st_size <= limit, "invalid input " + p.name)
    return p.read_bytes()


def read(p):
    return json.loads(raw(p))


def write(name, blob, create=False):
    target = TEAM / name
    require(target.resolve() == target and target.parent == TEAM
            and not target.is_symlink(), "invalid destination")
    if create and not target.exists():
        with target.open("xb") as out:
            out.write(blob)
    require(raw(target) == blob, "mismatch " + name)
    return digest(blob)


def record(name, obj, create=False):
    return write(name, serial(obj), create)


def snapshot():
    source = dict(PINS)
    for key, pin in source.items():
        require(digest(raw(LAB / key)) == pin, "root pin " + key)
    protocol = read(LAB / "protocol.json")["data"]
    source["Study.md"] = protocol["spec"]
    for f in ("rules.py", "sim.py", "tape.py"):
        source["engine/" + f] = protocol["rules"][f]
    for f in ("bin", "json"):
        source["inputs/majors." + f] = protocol["sources"]["majors"][f]
    original = read(LAB / "run01/receipt.json")
    require(original["plan"] == PINS["protocol.json"], "Round 1 reference")
    [source["run01/arm-11.json"]] = [r["sha"] for r in original["records"]
                                      if r["worker"] == 11]
    later = read(LAB / "teams/later_prices/Receipt.json")
    require(later["inputs"]["manifest"] == PINS["later_archive/Manifest.json"],
            "later reference")
    for f in ("Calendar.json", "Results.json"):
        source["teams/later_prices/" + f] = later["records"][f]
    manifest = read(LAB / "later_archive/Manifest.json")
    require(manifest["complete"] is True and manifest["error"] is None
            and manifest["hours"] == later["inputs"]["rows"] == 20_496, "coverage")
    universe = {(s, m) for s in SYMS for m in LATE}
    require(len(manifest["sources"]) == len(later["inputs"]["raw"]) == 28, "pairs")
    for item in manifest["sources"]:
        s, m = item["symbol"], item["month"]
        universe.remove((s, m))
        name = f"{s}-1h-{m}.zip"
        record = later["inputs"]["raw"][s + "|" + m]
        require(item["file"] == name and item["hours"] == item["bars"] == record["hours"]
                and item["missing"] == item["inactive"] == 0
                and record["zip"] == item["sha256"] and record["side"] == item["checksum_sha256"],
                "manifest mismatch " + name)
        source["later_archive/" + name] = record["zip"]
        source["later_archive/" + name + ".CHECKSUM"] = record["side"]
    require(not universe, "absent series")
    for key, pin in source.items():
        require(digest(raw(LAB / key)) == pin, "pinned source " + key)
    scope = ("teams/turnover_question/README.md", "teams/price_room/README.md",
             "teams/low_turnover/README.md", "teams/creative_friction/Plan.md",
             "teams/later_prices/README.md", "later_archive/Plan.md",
             HERE + "/Plan.md", HERE + "/Schema.md", HERE + "/record.py")
    source.update({f: digest(raw(LAB / f)) for f in scope})
    return source


def verify_freeze(pin):
    p = TEAM / "Freeze.json"
    require(digest(raw(p)) == pin, "freeze hash")
    require(read(p)["source"] == snapshot(), "inputs changed")
    return pin


def files(names):
    return {n: digest(raw(TEAM / n)) for n in names}


def seal_contents(pin):
    return dict(freeze=verify_freeze(pin), codes=files(CODE),
                fixtures=files(["Tested.json"]), python=platform.python_version())


def verify_seal(pin):
    p = TEAM / "Seal.json"
    require(digest(raw(p)) == pin, "seal hash")
    entry = read(p)
    require(entry["method"] == seal_contents(entry["method"]["freeze"]), "method changed")
    return pin


def save_once(name, obj):
    require(not (TEAM / name).exists(), "already saved " + name)
    print(name, record(name, dict(utc=instant(), **obj), True))


def validate_runtime():
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "use Python 3.12 -B")


if __name__ == "__main__":
    validate_runtime()
    match sys.argv[1:]:
        case ["freeze"]:
            save_once("Freeze.json", dict(source=snapshot(), python=platform.python_version()))
        case ["seal", pin]:
            save_once("Seal.json", dict(method=seal_contents(pin)))
        case ["verify", pin]:
            print("verified", verify_seal(pin))
        case _:
            raise SystemExit("record.py freeze | seal FREEZE_SHA | verify SEAL_SHA")
