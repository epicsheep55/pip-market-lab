"""PIP-286. Read the pinned, completed PIP-236 study locally. No write path."""
import builtins
import datetime as dt
import hashlib
import json
from pathlib import Path
import re
import sys
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2] / "broad_catalog"
SCHEDULE = "fe8276df4a68f1e4727ffc3f255cddde5c1a99c96476b25fa0b5a4e537b0c571"
FIRST_CLAIM = "a9dc881046c376befc9a9100b1b0ddda776a4765c0f5eb2e15830b2b4e5664b7"
FIRST_VISIT = "cb5e94d77a6d0143a92f2c06aab4a33bf0e265387c17749a677c1eee57e45768"
SLOTS = [f"{h:02d}40" for h in range(0, 24, 2)]
MODULES = ("model", "pages", "independent.rules", "independent.sequence",
           "independent.ledger", "run", "outcome")
FILES = tuple(k.replace(".", "/") + ".py" for k in MODULES) + ("Protocol.md", "tests.py")
NAMES = {f"{k}-{s}.json" for k in ("Claim", "Visit") for s in SLOTS}


class Invalid(ValueError):
    """A local input could not be verified. Do not calculate a partial result."""


def _require(test, reason):
    if not test:
        raise Invalid(reason)


def _now_ms():
    return int(dt.datetime.now(dt.UTC).timestamp() * 1000)


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _read(root, name):
    p = root / name
    _require(p.is_relative_to(root) and p.resolve(strict=True) == p and p.is_file()
             and p.stat().st_size <= 8_000_000, "local file")
    return p.read_bytes()


def _json(blob):
    obj = json.loads(blob.decode("ascii"))
    canonical = json.dumps(obj, ensure_ascii=True, sort_keys=True, allow_nan=False,
                           separators=(",", ":")) + "\n"
    _require(canonical.encode("ascii") == blob and type(obj) is dict, "noncanonical record")
    return obj


def _methods(root):
    """Verify every source byte against the known schedule before loading any code."""
    schedule = _read(root, "Schedule.json")
    _require(_sha(schedule) == SCHEDULE, "schedule pin")
    plan = _json(schedule)
    _require(plan["slots"] == SLOTS and set(plan["sources"]) == set(FILES), "method set")
    frozen = {k: _read(root, k) for k in FILES}
    _require({k: _sha(b) for k, b in frozen.items()} == plan["sources"], "method pins")
    frozen["Schedule.json"] = schedule

    # PIP-236 uses top-level names that overlap the supplement's reviewer. Load
    # only pinned bytes with a private import table and no changes to sys.path,
    # sys.modules or files. Transport and timer dependencies are unavailable.
    local = {k: ModuleType(k) for k in (*MODULES, "independent", "sys",
                                        "http.client", "threading", "time")}
    local["sys"].__dict__.update(path=[], flags=sys.flags, version_info=sys.version_info,
                                 dont_write_bytecode=sys.dont_write_bytecode)

    def lookup(name, globals=None, locals=None, fromlist=(), level=0):
        if level:
            _require(level == 1 and name in ("rules", "sequence"), "relative import")
            return local["independent." + name]
        if name in local:
            return local[name]
        return builtins.__import__(name, globals, locals, fromlist, level)

    for key, file in zip(MODULES, FILES[:len(MODULES)], strict=True):
        mod = local[key]
        mod.__file__ = str(root / file)
        mod.__builtins__ = dict(vars(builtins), __import__=lookup)
        if key.startswith("independent."):
            setattr(local["independent"], key.split(".")[1], mod)
        exec(compile(frozen[file], mod.__file__, "exec"), vars(mod))
    return local, frozen


def _receipt_names():
    found = {p.name for g in ("Claim-*.json", "Visit-*.json") for p in ROOT.glob(g)}
    _require(found <= NAMES, "unexpected local receipt")
    return found


def _validate_records(records, now):
    for name, blob in records.items():
        if name not in NAMES:
            continue
        obj = _json(blob)
        if name.startswith("Claim-"):
            _require(set(obj) == {"slot", "previous", "schedule", "at"}
                     and type(obj["at"]) is int and obj["at"] <= now, "claim fields")
            continue
        _require(set(obj) == {"slot", "schedule", "claim", "attribution", "attempted",
                              "begin", "finish", "status", "pages", "rows", "screen", "halted"}
                 and type(obj["finish"]) is int and obj["finish"] <= now, "visit fields")
        _require(all(set(p) == {"start", "count", "total", "next", "sync", "sent",
                                "received", "bytes", "hash"} for p in obj["pages"]), "page fields")


def _validated(head, final):
    _require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
             and sys.flags.no_site and sys.dont_write_bytecode, "use Python 3.12 -B -I -S")
    _require(all(type(x) is str and re.fullmatch("[a-f0-9]{64}", x) for x in (head, final)),
             "two lowercase SHA-256 pins required")
    # Check the operator's final before listing claims or reading any observations.
    _require((ROOT / "Final.json").is_file(), "original final missing")
    final_bytes = _read(ROOT, "Final.json")
    _require(_sha(final_bytes) == final, "original final pin")
    original = _json(final_bytes)
    _require(original["head"] == head and original["schedule"] == SCHEDULE
             and original["slots"] == SLOTS and original["independent_agreement"] is True,
             "original final header")
    local, frozen = _methods(ROOT)
    run, outcome = local["run"], local["outcome"]
    now = _now_ms()
    if original["halt"] is None:
        last = SLOTS[-1]
        cutoff = run.clock(last) + (run.WIDTH if original["visits"][last] is None else 0)
        _require(now >= cutoff, "original still pending")
    names = _receipt_names()
    records = {k: _read(ROOT, k) for k in sorted(names)}
    records.update({"Schedule.json": frozen["Schedule.json"], "Final.json": final_bytes})
    hashes = {key: _sha(blob) for key, blob in records.items()}
    _require(hashes.get("Claim-0040.json") == FIRST_CLAIM
             and hashes.get("Visit-0040.json") == FIRST_VISIT, "first receipt pins")
    _validate_records(records, now)

    # All original parsers read the verified in-memory bytes. The history checker
    # still inspects file presence and the entire claim chain in the fixed directory.
    snapshot = frozen | records
    run.raw = snapshot.__getitem__
    state = run.history()
    _require(state["head"] == head and state["schedule"] == SCHEDULE
             and state["slots"] == SLOTS, "original history")
    # PIP-236 rules.normal validates all fields, canonical numeric strings, bounds
    # and nulls during its screen reconstruction, including for unknown visits.
    _require(local["independent.ledger"].validate(state), "original chronology")
    for observation in state["visits"]:
        if observation is not None:
            expected = local["model"].screen(observation["rows"], observation["status"] == "complete")
            _require(run.encode(expected) == run.encode(observation["screen"]), "screen types")
    rebuilt = outcome.analyze(state, len(SLOTS))
    _require(run.encode(rebuilt) == final_bytes, "original final reconstruction")
    _require(names == _receipt_names() and all(_read(ROOT, k) == b for k, b in snapshot.items()),
             "inputs changed during validation")
    return dict(state, original=original, source_hashes=hashes)


def load_final(expected_head: str, expected_final: str) -> dict:
    """Require both operator pins. No provisional, selectable or remote sources."""
    try:
        return _validated(expected_head, expected_final)
    except Invalid:
        raise
    except Exception as err:
        raise Invalid("original validation failed (" + type(err).__name__ + ")") from None
