"""Read-only offline verification. Run from the lab root with Python 3.12 -B -I -S."""
import ast
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
TRIAL = FIXED / "operator/trial01"


def need(value, why):
    if not value:
        raise AssertionError(why)


def surface():
    base = (TRIAL / "data/entry_quotes.py").read_text(encoding="utf-8-sig")
    lab = (HERE / "dispatcher.py").read_text(encoding="utf-8")
    # Every parsing condition before the original route-and-possible-retry
    # block should be the frozen parser verbatim.
    start = base.index("    if any(data.get(k) not in")
    end = base.index("    try:\n        _route(c, data, src, dst, raw, out)", start)
    need(base[start:end] in lab, "Order response checks changed")
    tree = ast.parse(lab)
    functions = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    send, = [n for n in calls if n.func.id == "request"]
    need(ast.literal_eval(send.args[1]) == "GET", "transport changed")
    need(len([n for n in calls if n.func.id == "_leg"]) == 2, "extra leg")
    need(len([n for n in ast.walk(functions["dispatch"]) if isinstance(n, ast.Await)]) == 2,
         "extra dispatch await")
    need(len([n for n in ast.walk(functions["_leg"]) if isinstance(n, ast.Call)
              and isinstance(n.func, ast.Name) and n.func.id == "_leg"]) == 0, "recursive retry")
    need(not any(isinstance(n, ast.Name) and n.id in {"_request", "enrich_quotes"}
                 for n in ast.walk(tree)), "transport default")
    need(not any(isinstance(n, ast.keyword) and n.arg in {"alternate", "narrow_bridge"}
                 for n in ast.walk(tree)), "alternate hint")
    need(all(v is None for v in functions["dispatch"].args.kw_defaults), "implicit method or guard")
    # Compare actual dictionaries. Only the fixed endpoint decision changes.
    staged_leg, = [n for n in ast.parse(base).body if getattr(n, "name", None) == "_leg"]
    wire, = [n.value for n in ast.walk(staged_leg)
             if isinstance(n, ast.keyword) and n.arg == "params" and isinstance(n.value, ast.Dict)]
    params, = [n.value for n in ast.walk(functions["_order_params"]) if isinstance(n, ast.Return)]
    need(ast.dump(wire) == ast.dump(params), "different Order wire dictionary")
    return dict(injected_get_sites=1, leg_call_sites=2, retry_sites=0, exact_order_checks=True)


def check():
    need(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    owners = json.loads((HERE / "Owners.json").read_bytes())
    need([v["id"] for v in owners] == ["routing", "barriers", "critic"]
         and all(v["task"] and (HERE / v["file"]).is_file() for v in owners), "missing owner")
    files = {"dispatcher": HERE / "dispatcher.py", "protocol": FIXED / "evidence50/protocol/Protocol.md",
             "deadline": FIXED / "validation/publication/data/reference_deadline.py"}
    for name in ("data/entry_quotes.py", "data/market_checks.py", "data/route_preview.py",
                 "data/reference_rate.py", "data/select_preview.py", "data/recheck.py",
                 "live/admission.py", "live/routes.py", "agents/proof.py", "core/models.py"):
        files[name] = TRIAL / name
    results = {"sources": {key:sha256(path.read_bytes()).hexdigest() for key, path in files.items()},
               "surface":surface()}
    for name in ("prices", "barriers/order", "critic/check", "critic/mixed", "critic/precision",
                 "critic/late"):
        results[name] = run_path(str(HERE / (name+".py")))["check"]()
    return results


if __name__ == "__main__":
    current = check()
    need(current == json.loads((HERE / "Result.json").read_bytes()), "source or evidence changed")
    print("PASS. One lab reader per assignment. No external requests.")
