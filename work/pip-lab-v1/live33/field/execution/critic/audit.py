"""PIP field review. Synthetic clock challenges. No observer import or run."""
import ast
from hashlib import sha256
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]/"operator"
PINS = {
    "First.json":"ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517",
    "Protocol.md":"61eb388cdeaec367de75960377f157871f7130e99923db1ffab619eb96a9a6eb",
    "observe.py":"acdcd85f273ebdaa0564c100736c4eb4d831011ae4a65ab0c88d89d45b9ce14d",
}


def pinned():
    src = {}
    for name, digest in PINS.items():
        data = (ROOT/name).read_bytes()
        assert sha256(data).hexdigest() == digest, name
        src[name] = data
    tree = ast.parse(src["observe.py"])
    text = ast.unparse(tree)
    assert "c['quote_at'] <= c['exit_quote_at'] <= t <= c['quote_at'] + 60" in text
    assert "x > 0" in text and "0 <= t - x <= 90" in text
    assert "for at in (r['at'], t)" in text
    assert "now_ms=math.ceil(t * 1000)" in text
    assert "fresh_until_ms=math.floor(m['fresh_until'] * 1000)" in text
    loop, = [n for n in ast.walk(tree) if isinstance(n,ast.While)]
    assert "stop = time.monotonic() + 510" in text
    assert ast.unparse(loop.test) == "time.monotonic() < stop"
    assert "monotonic" not in ast.unparse(ast.Module(loop.body,[]))
    assert "earlier of the two leg clocks" in src["Protocol.md"].decode()
    return json.loads(src["First.json"])


def valid_clock(x):
    return type(x) in (int,float) and x > 0 and math.isfinite(x)


def pair(buy, sale, now):
    return (all(valid_clock(x) for x in (buy,sale,now))
            and buy <= sale <= now and now-min(buy,sale) <= 60)


def evidence(observation, migration, ballot, capture):
    return (all(valid_clock(x) for x in (observation,migration,ballot,capture))
            and ballot <= capture and max(observation,migration) <= ballot
            and capture-min(observation,migration) <= 90)


def aggregate(cycle, expected, counts):
    """Necessary consistency tests only, never a technical or eligibility verdict."""
    if type(cycle) is not int or cycle != expected or type(counts) is not dict:
        return "missing"
    fields = "candidates requested complete now_ms fresh_until_ms".split()
    if any(type(counts.get(k)) is not int or counts[k] < 0 for k in fields):
        return "missing"
    n,r,c,t,end = (counts[k] for k in fields)
    if not (0 < t and 0 <= c <= r <= n <= 3) or bool(c) != bool(end):
        return "conflict"
    if not c:
        return "no_pair"
    if end > t+60000:
        return "conflict"
    if c != 1 or t == end+1:
        return "unresolved"
    return "clock_consistent" if end >= t else "expired"


def check():
    first = pinned()
    assert first["cycle"] == 17738
    assert first["counts"]["now_ms"] == math.ceil(first["at"]*1000)
    assert first["counts"]["requested"] == first["counts"]["complete"] == 0
    assert first["skipped"] == 3 and first["failed"] == 0
    assert aggregate(first["cycle"],17738,first["counts"]) == "no_pair"
    assert aggregate(first["cycle"],17739,first["counts"]) == "missing"

    cases = [
        (100,102,160,True), (100,102,160.000001,False), (100,102,161,False),
        (100,102,101,False), (102,100,103,False), (100,None,103,False),
        (None,102,103,False), (100,102,float("nan"),False), (True,2,3,False),
    ]
    for buy,sale,now,ok in cases:
        assert pair(buy,sale,now) == ok
    assert 161-102 <= 60 and not pair(100,102,161)
    facts = [
        (100,105,180,190,True), (100,105,180,190.000001,False),
        (105,100,180,190.000001,False), (181,105,180,190,False),
        (105,181,180,190,False), (100,None,180,190,False),
        (False,105,180,190,False), (100,105,180,179,False),
    ]
    for observed,migrated,ballot,capture,ok in facts:
        assert evidence(observed,migrated,ballot,capture) == ok
    sample = dict(candidates=3,requested=1,complete=1,now_ms=160000,fresh_until_ms=160000)
    mutations = [
        ({}, "clock_consistent"), ({"now_ms":160001},"unresolved"),
        ({"now_ms":160002},"expired"), ({"now_ms":99999},"conflict"),
        ({"complete":0},"conflict"), ({"complete":True},"missing"),
        ({"requested":0},"conflict"), ({"fresh_until_ms":0},"conflict"),
        ({"now_ms":None},"missing"), ({"complete":2,"requested":2},"unresolved"),
    ]
    for edits,outcome in mutations:
        assert aggregate(8,8,sample|edits) == outcome
    assert aggregate(8,9,sample) == aggregate(None,9,None) == "missing"
    # A final iteration may enter before the cutoff and complete after it.
    start, finish = 509999,510001
    assert start < 510000 < finish
    return dict(first_cycle=17738,first_checks=0,first_freshness="no_pair",
                leg_cases=len(cases),evidence_cases=len(facts),aggregate_cases=len(mutations),
                prior_cycle_reusable=False,completion_deadline_proven=False,
                limit="Synthetic clocks only. No inference of continuous coverage, completion time or approval.")


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
