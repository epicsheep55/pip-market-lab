"""Independent black-box checks of the offline operator boundary."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
assert sys.flags.isolated and sys.flags.no_site and len(sys.argv) == 1
here = Path(__file__).resolve().parent
base = here.parents[1]
source = base / "ops/decision.py"
fixture = base / "execution/round27/test_handoff.py"
previous = base / "evidence/round25/Status.json"


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def sources():
    return {p.relative_to(base).as_posix():fingerprint(p) for p in (source,fixture,previous)}


before = sources()
assert fingerprint(previous) == "c5fda3f63006c3bef5987ad59b45293fa4b922c416024206e254e79f1b5ba178"
assert fingerprint(fixture) == "82aa2cf76bea7e6c8084cb758aa83cbbe26cd4ae82e1b741efc599b7995991b7"
inspect = runpy.run_path(str(source))["inspect_pair"]
x = runpy.run_path(str(fixture))
pack, seal = x["pack"], x["seal"]
q, veto = x["evidence"](True), x["evidence"](False)
raw, no = pack(q), pack(veto)
review, veto_review = x["review"](q), x["review"](veto)
cost, veto_cost = seal(review), seal(veto_review)
cases = {}


def check(label, expect, body=raw, supplied=cost, at=1000):
    output = inspect(body, at, supplied)
    assert label not in cases and type(output) is dict
    assert output["accepted_pair"] is False and output["live_authority"] is False
    assert type(output["verified_trades"]) is int and output["verified_trades"] == 0
    flags = [output[k] for k in ("market_diagnostic","measured","consistent")]
    assert all(type(v) is bool for v in flags)
    expected = {
        "unconfirmed_source":[True,True,True], "reference_vote_block":[True,True,False],
        "cost_record_missing_or_invalid":[True,True,False], "screen_failed":[True,True,False],
        "price_evidence_missing":[True,False,False], "invalid_market":[False,False,False],
        "invalid_input":[False,False,False]}
    assert output["reason"] == expect and flags == expected[expect], (label,output)
    cases[label] = expect


bad = "cost_record_missing_or_invalid"
check("self-sealed", "unconfirmed_source")
check("veto preserved", "reference_vote_block", no, veto_cost)
check("different vote old receipt", "reference_vote_block", no, cost)
check("wrong ballot review", bad, raw, veto_cost)
check("veto without cost", "reference_vote_block", no, None)
check("equivalent JSON with different bytes", "unconfirmed_source", raw+b" ")
for side in ("buy", "sale"):
    missing = deepcopy(q)
    missing["receipts"][side] = missing["screen"][side] = None
    missing["missing"][side] = "timeout"
    check("absent "+side, "price_evidence_missing", pack(missing))
    mixed = deepcopy(q)
    mixed["receipts"][side]["source"] = "other"
    check("foreign "+side+" receipt", "price_evidence_missing", pack(mixed))
for field in ("pool","mint","lot","principal","sale_minimum","at","source_ref"):
    changed = deepcopy(review)
    value = changed["binding"][field]
    changed["binding"][field] = value+1 if type(value) is int else "mismatch"
    check("rebound "+field, bad, supplied=seal(changed))
for fee, answer in ((0,"unconfirmed_source"),(119400,"unconfirmed_source"),(119401,"screen_failed")):
    changed = deepcopy(review)
    changed["terms"]["rent"] = fee
    check("revised setup "+str(fee),answer,supplied=seal(changed))
changed = deepcopy(review)
changed["terms"]["entry_fees"]["network"] = 0
check("invented lower network cost", "unconfirmed_source", supplied=seal(changed))
check("expired receipt", bad, supplied=seal(review | {"expires_at":1000}))
check("self-asserted approval",bad,supplied=seal(review | {"live_authority":True}))
check("rewritten old digest",bad,supplied=pack(json.loads(cost) | {"expires_at":1001}))
for label,data in (("absent",None),("malformed",b"{"),("boolean",b"true"),
                   ("repeated key",b'{"digest":"copy",'+cost[1:])):
    check("review "+label,bad,supplied=data)
for label,data in (("bad JSON",b"{"),("duplicate screen",b'{"screen":null,'+raw[1:]),
                   ("wrong venue",pack(q | {"venue":"other"})),("false authority",pack(q|{"approved":True}))):
    check(label,"invalid_market",body=data)
for at in (999,1001):
    check("clock "+str(at),"invalid_market",at=at)
for i,at in enumerate((True,1000.0,0,-1,2**53)):
    check("bad clock "+str(i),"invalid_input",at=at)
for i,data in enumerate((b"",bytearray(raw),raw.decode("ascii"),b"x"*262145)):
    check("bad raw type or size "+str(i),"invalid_input",body=data)
for i,data in enumerate((b"",bytearray(cost),b"x"*65537)):
    check("bad review type or size "+str(i),"invalid_input",supplied=data)
check("repeat after all mutations", "unconfirmed_source")
assert before == sources()
result = dict(synthetic=True,checked=len(cases),accepted_pairs=0,verified_trades=0,
              live_authority=False, sources=before, check=fingerprint(here/"check.py"),
              reason_counts={s:list(cases.values()).count(s) for s in sorted(set(cases.values()))},
              cases=cases)
target = here / "Checks.json"
encoded = (json.dumps(result,indent=2)+"\n").encode("utf-8")
if not target.exists() or target.read_bytes() != encoded:
    target.write_bytes(encoded)
assert json.loads(target.read_bytes()) == result
print(len(cases), "passed", result["reason_counts"],fingerprint(target))
