"""Static review of portable test coverage. No imports from the proposed app."""
import ast
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve()
BASE = HERE.parents[4]/"operator/trial02/tests/test_direct_usdc_preview.py"
TARGET = HERE.parents[1]/"tests/test_reference_roundtrip.py"
TARGET_SHA = "304909edfe528ceabe8d2546c062ac8aa12b504f9657b3f5e62af9ae7027b134"
PROPOSED = HERE.parents[3]/"operator/trial01/data/entry_quotes.py"


def baseline():
    raw = BASE.read_bytes()
    assert sha256(raw).hexdigest()=="d64562d98b2780033115e9363dbf853c202d06556fb162abbbf3c00cdc719e08"
    tree = ast.parse(raw)
    methods = {n.name:ast.unparse(n) for n in ast.walk(tree)
               if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
    assert "MockTransport(self.reply)" in methods["asyncSetUp"]
    assert "/swap/v2/build" in methods["reply"]
    assert "1 + int(side)" in methods["test_invalid_leg_clears_previous_public_evidence_without_retry"]
    # Correctly rounded 75-bps minimum is identical at both adjacent nominals.
    assert [x-(x*3//400) for x in (500000,499999)] == [496250,496250]
    return dict(minimum=496250,nominal_difference=1)


def checkpoints():
    """Trace the preview branch by source position, without loading the module."""
    raw = PROPOSED.read_bytes()
    assert sha256(raw).hexdigest()=="bd9841e6da80358092c7f9deeb9c7a84e20f1fb3688f40de7f249062bff7b9e1"
    methods = {n.name:n for n in ast.parse(raw).body
               if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
    guard = ast.unparse(methods["_reference_check"])
    assert "valid is not True" in guard and "except Exception:" in guard
    assert guard.count("expired market evidence")==2
    assert guard.count("time.monotonic() >= deadline")==2
    def sequence(node,names):
        return [c.func.id for c in sorted(ast.walk(node),key=lambda n:getattr(n,"lineno",0))
                if isinstance(c,ast.Call) and isinstance(c.func,ast.Name) and c.func.id in names]
    outer = sequence(methods["enrich_quotes"],{"_reference_check","_leg"})
    assert outer == ["_reference_check","_leg","_leg","_reference_check"]
    branch, = [n for n in methods["_leg"].body
               if isinstance(n,ast.If) and ast.unparse(n.test)=="preview_point"]
    inner = sequence(branch,{"_reference_check","_request","_leg"})
    assert inner == ["_reference_check","_request","_reference_check"]
    assert isinstance(branch.body[-1],ast.Return)
    sent = 0
    history = []
    for operation in outer:
        for step in (inner if operation=="_leg" else [operation]):
            if step=="_request":
                sent += 1
            else:
                history.append(sent)
    assert history==[0,0,1,1,2,2]
    # Request-count-only guard cannot isolate the second check at the same count.
    assert [next(i+1 for i,n in enumerate(history) if n>=k) for k in (0,1,2)] == [1,3,5]
    return history


def check():
    facts = baseline()
    trace = checkpoints()
    raw = TARGET.read_bytes()
    assert sha256(raw).hexdigest()==TARGET_SHA
    candidate = ast.parse(raw)
    methods = {n.name:n for n in ast.walk(candidate) if isinstance(n,ast.AsyncFunctionDef)}
    tests = {name for name in methods if name.startswith("test_")}
    helper = methods["read_pair"]
    text = ast.unparse(helper)
    assert "MockTransport(reply)" in text and "trust_env=False" in text
    assert "reference_guard=reference_guard" in text and "preview=True" in text
    assert "params.multi_items()" in text and "/swap/v2/build" in text
    assert "return guard(len(reviews))" in text
    assert "clear_quote(" not in text
    refusal, = [n for n in helper.body if isinstance(n,ast.If) and ast.unparse(n.test)=="result.quote_full"]
    negative = ast.unparse(ast.Module(refusal.orelse,[]))
    assert "self.assertIs(result.quote_full, False)" in negative
    assert "self.assertIsNone(getattr(result, field)" in negative
    assert "(result.quote_pool, result.quote_mint_in_scope)" in negative
    fields, = [ast.literal_eval(n.iter) for n in refusal.orelse if isinstance(n,ast.For)]
    assert set(fields)=={"quote_at","exit_quote_at","entry_quote_raw","tokens_quote_raw",
                         "return_quote_raw","impact_pct","quote_usdc_price"}
    # Every cleared field is checked for a prior value before the mock is called.
    before = [n for n in helper.body if isinstance(n,ast.Expr)
              and ast.unparse(n).startswith("self.assert")
              and n.lineno < next(s.lineno for s in helper.body if isinstance(s,ast.AsyncWith))]
    prior = ast.Module(before,[])
    prechecked = {n.attr for n in ast.walk(prior)
                  if isinstance(n,ast.Attribute) and ast.unparse(n.value)=="token"}
    assert prechecked == set(fields)|{"quote_pool","quote_mint_in_scope","quote_full"}
    pre = ast.unparse(prior)
    assert "self.assertIs(token.quote_full, True)" in pre
    assert "(now - 120, now - 119, 0.999)" in pre and "(USDC_POOL, MINT)" in pre
    assert "value is not None" in pre
    assert "self.assertLess(token.exit_quote_at, result.quote_at)" in text
    lapse = methods["test_reference_guard_lapse_at_each_checkpoint"]
    phase, = [ast.literal_eval(n.value) for n in lapse.body
              if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=="phases"]
    assert phase == trace
    lapse_text = ast.unparse(lapse)
    assert "phases[:stop]" in lapse_text and "stop <= 3" in lapse_text
    assert "expired market evidence" in lapse_text
    marker = ast.unparse(methods["test_one_atom_hidden_mismatch_stops_before_sale"])
    assert "entry_out=499999" in marker and "unsupported or inconsistent route preview" in marker
    dynamic = ast.unparse(methods["test_dynamic_route_stops_at_first_refusal"])
    assert "candidateSwaps" in dynamic and "1 + int(side)" in dynamic
    assert "unsupported route split" in dynamic
    return dict(**facts,guard_phases=trace,old_request_only_stops=[1,3,5],
                test_sha256=TARGET_SHA,prior_fields_checked=len(prechecked),
                independently_cleared_fields=len(fields)+3,methods=len(tests),
                limit="Static source review only. The operator runs the portable tests.")


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
