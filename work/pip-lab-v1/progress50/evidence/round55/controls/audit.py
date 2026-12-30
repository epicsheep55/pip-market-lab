"""Verify the complete PIP-398 presentation from its supplied rows, without editing it.

Only the caller's separate approved document fingerprint can establish that a
consistent model came from the intended record or that no final rows were lost.
"""
from functools import cache
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


_BASE = Path(__file__).resolve().parents[2] / "round49"
PIN = "afbe5d7d3d06678738986080186bbccaa8033b84c5ce481552cd0163327d57f0"
MODULES = ("feed.py", "controls/audit.py", "months/audit.py", "status/audit.py",
           "fees/audit.py", "outliers/audit.py", "regimes/audit.py")


def _sealed(name, expected):
    path = _BASE / name
    if path.resolve() != path or not path.is_file():
        raise ValueError("Missing or redirected feed source")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError("Changed feed source")
    return raw


@cache
def _load():
    """Load the verified pure code once. Never cache inputs or presentation results."""
    pins = json.loads(_sealed("Pin.json", PIN))
    for name in MODULES:
        _sealed(name, pins[name])
    return run_path(str(_BASE / "feed.py"))


def _same(actual, expected):
    """Compare JSON types before values. Preserve list order and treat keys as unordered."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is dict:
        return (len(actual) == len(expected) and all(type(k) is str for k in actual)
                and all(k in actual and _same(actual[k], v) for k, v in expected.items()))
    if type(expected) is list:
        return (len(actual) == len(expected)
                and all(_same(a, b) for a, b in zip(actual, expected, strict=True)))
    return actual == expected


def validate(model):
    """Return None for a complete, consistent presentation or raise ValueError."""
    if type(model) is not dict or any(type(k) is not str for k in model) or "rows" not in model:
        raise ValueError("Expected the complete PIP-398 model")
    try:
        expected = _load()["build"](model["rows"])
        if not _same(model, expected):
            raise ValueError("Model does not match the original rows and presentation")
    except (KeyError, TypeError, ArithmeticError, OSError, RuntimeError, IndexError) as exc:
        raise ValueError("Unable to verify the original model") from exc
