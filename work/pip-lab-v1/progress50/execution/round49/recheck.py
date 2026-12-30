"""Reproduce the closed-reference test. No request client, scheduling or clock."""
import ast
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
SPECIALISTS = ("cash_cap", "quote_guard", "critic", "exact_units", "fee_room", "lot_floor",
               "repeat_asset", "setup_cost", "stop_gap")


def load(name):
    f = HERE/name
    assert f.resolve() == f
    return runpy.run_path(str(f))


def audit_call(fn, trace, pin):
    # The predicates were compiled from trusted files before this call.
    # Nothing supplied by a receipt is ever compiled or run as code.
    prohibited = {"open", "sleep", "socket", "connect", "send", "sendall", "urlopen", "stream",
                  "_request", "enrich_quotes", "_leg", "create_task", "run_until_complete",
                  "monotonic", "time", "timer", "compile", "eval", "system", "Popen"}
    seen = set()
    def note(frame, event, arg):
        # Python caches constant reader regexes on their first use. Compiling a
        # fixed regex is distinct from compiling received text as Python code.
        if frame.f_globals.get("__name__") == "re._compiler" and (
            (event == "call" and frame.f_code.co_name == "compile") or
            (event == "c_call" and arg.__module__ == "_sre" and arg.__name__ == "compile")
        ):
            return
        if event == "call":
            seen.add(frame.f_code.co_name)
            if frame.f_code.co_name == "<module>":
                assert frame.f_code.co_filename == "<pinned local fields>"
        elif event == "c_call":
            seen.add(arg.__name__)
    prior = sys.getprofile()
    sys.setprofile(note)
    try:
        result = fn(trace, pin)
    finally:
        sys.setprofile(prior)
    assert not (seen & prohibited), seen & prohibited
    return result


def projection(k, s):
    records = dict()
    pins = json.loads((HERE/"Pins.json").read_bytes())
    prior_bytes = (HERE.parent/"round47/Traces.json").read_bytes()
    assert sha256(prior_bytes).hexdigest() == "290e995e2d45ce613a88ff76d2c02ffafb66fe035e5ceb180a8c6ee9556a9e8c"
    prior = json.loads(prior_bytes)["cases"]
    prior_cases = dict(cold=prior["cold_bad_sale"]["before"], cold_higher=prior["direct_floor_control"]["before"],
                      warm_nonfinite=prior["warm_nonfinite"]["before"], original_sale_retry=prior["prior_pair_queue"])
    for name, t, expected in k["examples"]():
        immutable = deepcopy(t)
        assert s["seal"](t) == pins[name]
        recorded = [c["id"] for c in t["candidates"] if c["complete"]]
        if name in prior_cases:
            old = prior_cases[name]
            assert recorded == old["complete"]
            assert [(e["candidate"], e["phase"], e["start_ms"], e["end_ms"]) for e in t["events"]] == [
                (key, side, round(1000*start), round(1000*end)) for key,side,start,end in old["calls"]]
            assert {c["id"]: c["back"] for c in t["candidates"] if c["complete"]} == old["minima"]
        original = {}
        for c in t["candidates"]:
            if not c["complete"]:
                continue
            # Independently verify the stated original purchase and return, never the queue.
            obj = s["SimpleNamespace"](mint=c["mint"], pair=c["pool"], dex_id="pumpswap", quote_mint=s["SOL"])
            amount = s["OLD"](obj, t["events"][c["buy"]], {})
            back = s["OLD"](obj, t["events"][c["sale"]], {})
            assert (amount, back) == (c["tokens"], c["back"])
            original[c["id"]] = dict(token_units=str(amount), micro_usdc=str(back))
        out = audit_call(s["review"], t, pins[name])
        assert t == immutable and s["seal"](t) == pins[name]
        assert out["kept"] == list(expected) and set(expected) <= set(recorded)
        assert out["minima"] == {id_:original[id_] for id_ in expected}
        assert out["calls"] == out["delay_ms"] == 0 and out["live_authority"] is False
        assert out == s["review"](t, pins[name])
        records[name] = dict(starts=len(t["events"]), original=recorded, retained=out["kept"],
                             minima=out["minima"], old_schedule_matched=name in prior_cases)
    assert set(records) == set(pins)
    totals = [sum(len(r[f]) if f != "starts" else r[f] for r in records.values())
              for f in ("starts","original","retained")]
    assert totals == [42,15,13], totals
    return records


def negatives(k,s):
    def outcome(t, fn=s["review"]):
        untouched = deepcopy(t)
        result = audit_call(fn,t,s["seal"](t))
        assert t == untouched and result["calls"] == result["delay_ms"] == 0
        return "".join(result["kept"])
    original = load("Initial.py")["review"]
    extras = 0
    for table, pos, names in (("candidates",1,("mint","pool","id","principal","buy","sale","tokens","back")),
                              ("events",2,("body","src","dst","raw","candidate","slip_bps"))):
        for key in names:
            t = k["fixture"]()
            del t[table][pos][key]
            if key == "body":
                assert outcome(t, original) == ""  # first reader discarded unrelated candidates
            assert outcome(t) == "AC", key
            extras += 1
    for name in ("warm_nonfinite", "original_sale_retry"):
        t = next(t for n,t,_ in k["examples"]() if n == name)
        omitted = t["events"][3 if name == "warm_nonfinite" else 5]
        k["change"](omitted, lambda q:q["routePlan"][0].update(percent=99.99))
        assert "C" in outcome(t,original) and "C" not in outcome(t)
        extras += 1
    for ratio, keep in (("0.0025",True),("-0.0025",False),("0.002501",False),
                        ("0.00250001",True),("0.0025000100000000001",False)):
        t = k["fixture"]()
        k["change"](t["events"][0], lambda q:q.update(priceImpactPct=ratio))
        assert outcome(t) == ("ABC" if keep else "BC")
        extras += 1
    for code in (429,401,403,451):
        t = k["fixture"]()
        t["events"][3].update(code=code, body=None)
        assert outcome(t) == "A"
        extras += 1
    for side in (0,1):
        for field in ("taker","transaction","receiver","payer"):
            t = k["fixture"]()
            k["change"](t["events"][side], lambda q:q.update({field:"invented"}))
            assert outcome(t) == "BC"
            extras += 1
    assert extras == 33
    return extras


def verify():
    assert __debug__ and sys.version_info[:2] == (3,12)
    assert sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site
    s, k = load("shadow.py"), load("fixtures.py")
    for name in ("shadow.py","predicates.py","fixtures.py"):
        tree = ast.parse((HERE/name).read_bytes())
        assert not any(isinstance(n,(ast.AsyncFunctionDef, ast.Await)) for n in ast.walk(tree))
        imports = {alias.name for n in ast.walk(tree) if isinstance(n,ast.Import) for alias in n.names}
        imports |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        assert imports <= {"ast","collections","copy","decimal","functools","hashlib","json","pathlib","re","runpy","types"}
    records = projection(k,s)
    other = negatives(k,s)
    audits = {}
    for owner in SPECIALISTS:
        fn = load(owner+"/audit.py")["check"]
        audits[owner] = fn() if owner in ("quote_guard","cash_cap") else fn(k["fixture"],s["seal"],s["review"])
    counts = {owner:audits[owner][field] for owner,field in dict(critic="probes", exact_units="checks",
              fee_room="cases", lot_floor="traces", repeat_asset="total", setup_cost="shadow_cases",
              stop_gap="helper_cases").items()}
    assert sum(counts.values()) == 364
    assert audits["critic"]["same_observed_trace"] and audits["critic"]["separate_strict_outcomes"] == [[],["B"]]
    assert audits["cash_cap"]["paired_scenarios"] == 6
    paths = ("shadow.py", "predicates.py", "fixtures.py", "Initial.py", "recheck.py", "Pins.json",
             *(owner+"/audit.py" for owner in SPECIALISTS))
    return dict(issue="PIP-394", contributors=len(SPECIALISTS)+1, synthetic_only=True,
                original_starts=42, completed_original_pairs=15, unambiguous=13, retained=13,
                withheld_completed=2, missing_promoted=0, calls_added=0, scheduled_delay_ms=0,
                live_authority=False, verified_trades=0, source_comparisons=2, specialist_probes=counts,
                additional_controls=other, examples=records, existing_raw_pairs_recovered=0,
                result="Strict checks on observed candidate chains only. No alternate or historical price reconstruction.",
                pins_sha256={path:sha256((HERE/path).read_bytes()).hexdigest() for path in paths})


if __name__ == "__main__":
    report = verify()
    assert (HERE/"Results.json").read_bytes() == (json.dumps(report, sort_keys=True, indent=2)+"\n").encode("ascii")
    print("PIP-394 passed. All 13 supported pairs retained, two contradictions held, no missing outcome promoted.")
    print("8 synthetic batches, 42 frozen starts, 364 specialist probes, 33 additional controls, zero calls or scheduled waits.")
