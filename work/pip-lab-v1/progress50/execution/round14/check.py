"""PIP-299 aggregate reconciliation. No imports from operator or collection code."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import sys

if not (__debug__ and sys.version_info[:2] == (3,12) and sys.dont_write_bytecode):
    raise RuntimeError("Run with Python 3.12 -B")
lab = Path(__file__).resolve().parents[3]
diagnostic, originals = lab / "format_check", lab / "router_clock"
proofs = lab / "ops/window-receipts"
seal = "3f90f234462ce3cbde85b4eaff158c96892f91e6915e4c53143307d09d0f5eb2"


def unique(pairs):
    out = dict(pairs)
    assert len(out) == len(pairs)
    return out


def raw(p):
    assert p.resolve() == p and p.is_file()
    return p.read_bytes()


def digest(p):
    return sha256(raw(p)).hexdigest()


def decode(b):
    return json.loads(b, object_pairs_hook=unique)


assert digest(diagnostic/"Check.json") == seal
method = decode(raw(diagnostic/"Check.json"))["pinned"]
for name, expected in method["files"].items():
    assert digest(diagnostic/name) == expected
assert digest(originals/"Seal.json") == method["study"]
assert digest(lab/"ops/read_window.py") == method["operator"]

visits = {i:originals/f"Visit-{i:02d}.json" for i in range(22)}
stages = {i:diagnostic/f"Stages-{i:02d}15.json" for i in range(2,22)}
present = {i for i,f in visits.items() if f.is_file()}
assert set(originals.glob("Visit-*.json")) == {visits[i] for i in present}
assert set(diagnostic.glob("Stages-*.json")) == {stages[i] for i in present if i >= 2}
assert set(visits)-present == {13,14,15,16}

total, labels, stage_pin = Counter(), Counter(), sha256()
for i,f in visits.items():
    code = f"{i:02d}15"
    mark = proofs/f"route-{code}.sha256"
    if i not in present:
        assert not mark.exists()
        total["absent"] += 1
        continue
    b = raw(f)
    fingerprint = sha256(b).hexdigest()
    assert fingerprint == raw(mark).decode("ascii").strip()
    event = decode(b)
    assert type(event["index"]) is int and event["index"] == i
    # Project only sent-marker presence and original status. No payload interpretation.
    counts = Counter((("sent" in q),q["status"]) for q in event["quotes"].values())
    n = counts[True,"shape"]
    assert all(sent == (status != "absent_lot") for sent,status in counts)
    total["originals"] += 1
    total["sent"] += sum(v for (sent,_),v in counts.items() if sent)
    total["unsent"] += sum(v for (sent,_),v in counts.items() if not sent)
    total["format"] += n
    if i < 2:
        assert n == (0,2)[i]
        total["unlabeled"] += n
        continue
    side = raw(stages[i])
    stage_pin.update(sha256(side).digest())
    s = decode(side)
    assert set(s) == {"clock","seal","original","available","format_count","stages"}
    assert (s["clock"],s["seal"],s["original"]) == (code,seal,fingerprint)
    assert s["available"] is True and type(s["format_count"]) is int and s["format_count"] == n
    assert type(s["stages"]) is dict and all(type(x) is int and x>0 for x in s["stages"].values())
    assert sum(s["stages"].values()) == n
    labels.update(s["stages"])
    total["diagnostics"] += 1
    total["with_format"] += n > 0

assert stage_pin.hexdigest() == "d337124e4bcae3c9199bd0205e139f7baef7fdf136c62ac8b0b8a32463f65856"
assert total == dict(originals=18, absent=4, sent=402, unsent=66, format=36,
                     unlabeled=2, diagnostics=16, with_format=10)
assert labels == {"leg_fields":34} and labels.total()+total["unlabeled"] == total["format"]
print(json.dumps(dict(total=total,observed_stages=labels),sort_keys=True))
