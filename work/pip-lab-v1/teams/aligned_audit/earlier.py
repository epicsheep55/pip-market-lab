"""Pre-freeze counterexamples. Synthetic inputs only. No live study reader."""
import ast
import collections
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
import sys

assert sys.version_info[:2] == (3, 12) and __debug__
HOME = Path(__file__).resolve().parent
ROOT = HOME.parents[1]
INITIAL = "318e0d6ecddb83cf1248104aab8dcdc1511a3694144395b98167b4ec3b45795f"
SEAL = "51f01ee31dc2404e4d917d9d340fe9184eed7514e3f1cd8e0d885aa765a1ea9a"


def pinned(p, digest):
    assert p.resolve() == p
    raw = p.read_bytes()
    assert sha256(raw).hexdigest() == digest
    return raw


sealed = json.loads(pinned(HOME / "Seal.json", SEAL))
for name, digest in sealed["files"].items():
    pinned(HOME / name, digest)
Q = SimpleNamespace(**run_path(str(HOME / "oracle.py")))
A, B = Q.START, Q.START + 7200
pinned(ROOT / "edge/counts.py", "36f263fef561c66961f6e970763b6dc513d2ab3fdd82276f43e65df34f4cf76a")
C = SimpleNamespace(**run_path(str(ROOT / "edge/counts.py")))


def isolate(raw, names, scope):
    functions = [n for n in ast.parse(raw).body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert len(functions) == len(names)
    exec(compile(ast.Module(functions, []), "synthetic", "exec"), scope)
    return SimpleNamespace(**scope)


def encode(values):
    return json.dumps(values, separators=(",", ":"), allow_nan=False, sort_keys=True).encode()


R = SimpleNamespace(enc=encode, observe=lambda v, prior: dict(history_consistent=v["history"]))
CONVERT = isolate(pinned(ROOT / "edge/record.py", "d5c88d0a4bca3b17df286648bbd37c7e4d481035d8387f3f3230c8b8fc215e6f"),
                  {"convert"}, dict(collections=collections, review=R, analyse=C.analyse))
PRE = isolate(pinned(HOME / "prior-functions.txt", "a3334e831203c8e308b30f294bebd61f5dd941086f966f5fe7c46ecfc5839c70"),
              {"align", "grouped", "build", "check", "half"}, dict(collections=collections, c=C, o=CONVERT, r=R))


def wrap(items):
    return [dict(v, market=True, cur=dict(price=v["price"], observed_at=v["time"]), observed=None) for v in items]


def aggregate(items):
    return CONVERT.convert(wrap(items), collections.Counter(), A, B)


def duplicate_fixture():
    initial = Q.pair()
    historical = Q.item("earlier", -200, 8500, 100, set())
    changed = initial + [historical, historical.copy()]
    return initial, changed


def identical_originals(engine):
    one = Q.pair(0, base=0) + Q.pair(1, base=40) + Q.pair(2, base=60)
    two = Q.pair(0, base=35) + Q.pair(1, base=40) + Q.pair(2, base=60)
    first = aggregate(one)
    assert encode(first) == encode(aggregate(two))
    counts = [engine.grouped(items, A, B, first["paired"])["paired"]["primary"]["aligned"]
              for items in (one, two)]
    assert counts == [1, 0]
    x = Q.pair(veto=False)
    x.extend(dict(v, at=v["at"] + 1) for v in Q.pair(rival="c") if v["pool"][0] == "c0")
    y = [dict(v, yes=Q.P.VETO if v["pool"][0] == "b0" else set()) if v["pool"][0][0] in "bc" else v for v in x]
    first = aggregate(x)
    assert encode(first) == encode(aggregate(y))
    selected = [engine.grouped(case, A, B, first["paired"])["other_risk_pass"]["starts"] for case in (x, y)]
    assert selected == [0, 1]
    return {"same_original_different_aligned_counts": counts, "same_original_different_veto_subset": selected}


if __name__ == "__main__":
    original, doubled = duplicate_fixture()
    earlier, later = aggregate(original), aggregate(doubled)
    assert earlier["integrity"] and not later["integrity"] and later["excluded"] == {"duplicate": 2}
    out = PRE.build(wrap(doubled), collections.Counter(), A, B, earlier)
    assert out["clean"] is True
    print(json.dumps(dict(scope="Initial synthetic challenges", initial=INITIAL, original_integrity=True,
                         revised_input_integrity=False, previous_clean=True, **identical_originals(PRE)),
                     indent=2, sort_keys=True))
