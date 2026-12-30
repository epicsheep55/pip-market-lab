"""PIP-375. Only static source text and the fixed anonymous window are read."""
import ast
import hashlib
import json
from collections import Counter
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "steps"


def _pinned(name, digest):
    raw = (BASE/name).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == digest
    return raw


def _rows():
    return json.loads(_pinned("window/Rows.json", "81d49f7f978b99bd64f951aad278a314aad99205b63a84b20fdb329cc15f91e5"))


def check(rows):
    assert rows == _rows() and len(rows) == 179
    obs = ast.parse(_pinned("diagnosis/observe.py", "4220f3c7adf18fd59603d480eb9e21393ff790ff392779201bd6f7ee69610dae"))
    reader = ast.parse(_pinned("window/read.py", "02dd7059a59f43c4b327493c3c4d99c96d2f3340e0b8a31e729b6bd1463eba97"))
    src = ast.parse(_pinned("screen/strict/data/entry_quotes.py", "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496"))
    funcs = {n.name:n for n in obs.body if isinstance(n,ast.FunctionDef)}
    price = funcs["price"]
    init,loop,last,fallback = price.body
    assert ast.unparse(init.value) == "str(text or '').casefold()"
    assert ast.unparse(loop.body[0].test) == "part in v"
    assert ast.unparse(loop.body[0].body[0].value) == "tag"
    rules = ast.literal_eval(loop.iter)
    assert all(tag!="verified" for part,tag in rules)
    assert ast.unparse(last.test) == "v == 'verified'"
    assert last.body[0].value.value == "verified" and fallback.value.value == "other"

    def classify(text):
        value = str(text or "").casefold()
        return next((tag for part,tag in rules if part in value),
                    "verified" if value=="verified" else "other")

    # The matching predicate is distinct from the review's usable quote flag.
    assert "if r['quote']" in ast.unparse(reader)
    assert "quote_reason=price(c.get('quote_status'))" in ast.unparse(funcs["annotate"])
    assert "c['impact_pct'] > 1" in ast.unparse(funcs["infer"])
    nodes = {n.lineno:n for n in ast.walk(src) if isinstance(n,ast.stmt)}
    expected = {457:"missing",461:"unsupported",464:"invalid",467:"invalid"}
    preflight = {}
    for line,tag in expected.items():
        node = nodes[line]
        assert isinstance(node,ast.Return) and node.value.args[0].id=="empty"
        phrase, = [k.value.value for k in node.value.keywords if k.arg=="quote_status"]
        assert classify(phrase)==tag
        preflight[phrase]=tag
    assert ast.unparse(nodes[454].value) == "clear_quote(c, '')"
    assert ast.unparse(nodes[466].test) == "units != int(units)"
    assert "quote_full=False" in ast.unparse(nodes[433])
    literals = {n.value for n in ast.walk(src) if isinstance(n,ast.Constant)
                and type(n.value) is str}
    statuses = {n.exc.args[0].value for n in ast.walk(src) if isinstance(n,ast.Raise)
                and isinstance(n.exc,ast.Call) and n.exc.args and isinstance(n.exc.args[0],ast.Constant)
                and type(n.exc.args[0].value) is str}
    statuses.update(preflight)
    statuses.add("USDC price changed during voting. Fresh quotes needed")
    assert statuses <= literals
    unknown = sorted(s for s in statuses if classify(s)=="other")
    assert len(unknown)==9
    assert not any(classify(prefix+s)=="verified" for s in statuses for prefix in ("","entry ","exit "))
    assert classify("missing or unsupported route")=="unsupported"
    assert classify("unsupported intermediate asset")=="extra_asset"
    assert classify("unsupported SOL bridge")=="bridge"
    assert classify("wrong asset or amount")=="other"
    assert classify("unverified route preview market")=="other"
    assert classify(None)=="other" and classify("verified ")=="other"
    assert classify("verified")=="verified"

    tags = Counter(r["quote_reason"] for r in rows)
    assert tags == dict(safety=128,no_sale=14,impact=18,bridge=1,extra_asset=1,verified=17)
    assert all(r["macro_reason"]==r["inferred"] for r in rows)
    assert all(type(r["quote"]) is bool and (r["back"] is not None)==r["quote"] for r in rows)
    verified = [r for r in rows if r["quote_reason"]=="verified"]
    held = [r for r in verified if not r["quote"]]
    usable = [r for r in rows if r["quote"]]
    counts = Counter(str(r["principal"]) for r in held)
    assert counts == {"500000":7,"750000":2,"820000":7}
    assert all(r["inferred"]=="route_impact" and r["side"]=="unknown" for r in held)
    assert len(usable)==1 and usable[0] in verified and usable[0]["inferred"]=="cost"
    assert all(r["principal"] in (500000,750000,820000) for r in rows)
    assert not any(r["quote_reason"] in ("other","missing","unsupported","invalid")
                   or r["inferred"]=="size" for r in rows)
    assert all(type(r["principal"]) is int for r in rows)
    return dict(rows=len(rows),reason_counts=dict(tags),early_checks=preflight,
                observed_early_status_matches=0,observed_size_inferences=0,observed_other=0,
                strict_static_phrases_tested=len(statuses),unclassified_count=len(unknown),
                unclassified_failure_literals=unknown,verified_from_failure_literals=0,
                verified_labels=len(verified),verified_impact_holds_by_micro_usdc=dict(counts),
                verified_impact_side_unknown=len(held),usable=len(usable),usable_cost_holds=1,
                caution="Static phrases are possible examples only. Unknown failures map to other. A status label alone supplies no usable quote.")


if __name__=="__main__":
    print(json.dumps(check(_rows()),sort_keys=True))
