"""Independent audit of the pre-quote repetition fix. Read-only, no application imports."""
import ast
from copy import deepcopy
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
BASE = runpy.run_path(str(HERE.parent / "check.py"))
NOW, require = BASE["NOW"], BASE["require"]
SNAPSHOT = HERE.parents[1] / "baseline/data/review_memory.py"
CANDIDATE = HERE.parents[1] / "candidate/data/review_memory.py"
SAFETY = ("contract_safe", "mint_disabled", "freeze_disabled",
          "largest_pct", "top10_pct", "lp_locked_pct")


def review(ops, age=15, *, healthy=False, yes=("POSITION_SIZER",)):
    c = BASE["observed"](ops, 0, NOW-age, failure=not healthy)
    return BASE["record"](ops, c, NOW-age, yes=yes)


def step(ops, row, prior=None):
    history = {} if prior is None else {("m0", "p0"): prior}
    saved = deepcopy(row)
    ops["remember"](history, row, NOW)
    require(row == saved, "evidence or vote changed")
    return history.get(("m0", "p0"))


def controls(ops):
    owner = review(ops, 40, healthy=True)
    owner["evidence"]["largest_pct"] = 12
    issuer = review(ops, 40, healthy=True)
    issuer.update(reference_only=False)
    issuer["evidence"].update(dev_status="adverse observation on a prior mint", dev_rugs=1)
    rows = {"ownership or lock": owner, "creator veto": issuer}
    for label, status in [("unsupported path", "entry unsupported SOL bridge"),
                          ("entry impact", "Impact 2% exceeds the 1% cap on entry · exit quote skipped"),
                          ("creator risk or limit", "")]:
        row = review(ops, 40, healthy=True, yes=("POSITION_SIZER", "RUG_GUARD"))
        row.update(reference_only=False, vetoes=["MACRO_CHIEF"], quote_status=status,
                   sniper_trigger="Outside momentum range")
        row["evidence"].update(quote_status=status, change_5m=-5)
        if not status:
            row["dev_status"] = row["evidence"]["dev_status"] = "unresolved project risk"
        rows[label] = row
    return rows


def drop_only(ops, source):
    """Remove only the policy's save-back operation in a throwaway in-memory AST."""
    remember, = [n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)
                 and n.name == "remember"]
    gate, = [n for n in ast.walk(remember) if isinstance(n, ast.If)
             and any(isinstance(t, ast.Constant) and t.value == "RugCheck: ConnectTimeout"
                     for t in ast.walk(n.test))]
    restored, = [n for n in ast.walk(gate) if isinstance(n, ast.Assign)
                 and isinstance(n.value, ast.Name) and n.value.id == "prior"
                 and ast.unparse(n.targets[0]) == "history[key]"]
    class StripRestore(ast.NodeTransformer):
        def visit_Assign(self, node):
            return ast.copy_location(ast.Pass(), node) if node is restored else node
    mutant = dict(ops)
    isolated = StripRestore().visit(ast.Module([remember], []))
    require(not any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(isolated)), "import")
    exec(compile(isolated, "<drop-only mutation>", "exec"), mutant)
    return mutant


def mutation_control(old, new, mutant, prior, failed):
    """The original overwrites a genuine penalty. A drop-only edit also loses it."""
    replaced = step(old, failed, prior)
    require(replaced is not None and replaced.reason == "three missing signals", "original fallback")
    candidate = BASE["observed"](old, 0, NOW)
    require(prior.penalty(candidate, NOW) == 2 and replaced.penalty(candidate, NOW) == 0,
            "missing active penalty control")
    retained = step(new, failed, prior)
    require(step(mutant, failed, prior) is None and retained is prior and
            retained.penalty(candidate, NOW) == 2, "prior penalty not retained")


def verify_candidate(review_source: str, *, root=None):
    require(type(review_source) is str, "pass the proposed source text")
    root = Path(root) if root else BASE["STAGED"]
    old, _ = BASE["load"](root, SNAPSHOT.read_text(encoding="utf-8-sig"))
    new, _ = BASE["load"](root, review_source)
    observed = BASE["exercise"](new)
    require(observed == dict(repeated=[0, 0], recovered_before_shortlist=[[3, 0], [4, 0], [6, 0]],
            timeout_handoffs=0, clean_handoffs_without_competition=3, automatic_issuer_warnings=0),
            ("recovery or veto changed", observed))
    failed = review(old)
    # Reproduce the false penalty without using the implementation of the proposed fix.
    first = step(old, review(old, 45))
    require(not first.repeated and step(old, failed, first).repeated, "original symptom")
    require(step(new, failed) is None and step(new, failed, first) is first, "hint renewal")
    for suffix in ("ConnectTimeout", "ReadTimeout", "TimeoutError"):
        for container in (tuple, list):
            x = deepcopy(failed)
            x["evidence"]["notes"] = container(["RugCheck: " + suffix])
            require(step(new, x) is None and step(new, x, first) is first, suffix)

    # Change one field. Missing ordinary quote eligibility cannot waive confirmed risk.
    unchanged = []
    for name in SAFETY:
        unchanged.append((name, {name: False if name.endswith(("safe", "disabled")) else 12}))
    unchanged += [("stale", {"audit_at": NOW-700}), ("fresh", {"audit_at": NOW-25}),
                  ("negative migration", {"migration_verified": False}),
                  ("adverse issuer", {"dev_rugs": 1}), ("adverse distribution", {"dev_dumps": 1})]
    for note in ("RugCheck: HTTP 429", "RugCheck: invalid report", "Auxiliary: ConnectTimeout",
                 "RugCheck: ConnectTimeout suffix", "ConnectTimeout"):
        unchanged.append((note, {"notes": (note,)}))
    for label, changes in unchanged:
        x = deepcopy(failed)
        x["evidence"].update(changes)
        a, b = step(old, x), step(new, x)
        require(a is not None and vars_view(a) == vars_view(b), label)
    missing = deepcopy(failed)
    del missing["evidence"]["audit_at"]
    no_veto = deepcopy(failed)
    no_veto["vetoes"] = ["MACRO_CHIEF"]
    affirmative = review(old, yes=("POSITION_SIZER", "RUG_GUARD"))
    ordinary = review(old, healthy=True, yes=("POSITION_SIZER", "RUG_GUARD"))
    for x in [missing, no_veto, affirmative, ordinary]:
        require(vars_view(step(old, x)) == vars_view(step(new, x)), "scope widened")
    reasons = controls(old)
    mutant = drop_only(new, review_source)
    for reason, x in reasons.items():
        prior = step(old, x)
        require(prior and prior.reason == reason, ("missing control", reason))
        require(vars_view(prior) == vars_view(step(new, x)), reason)
        require(step(new, failed, prior) is prior, ("prior lost", reason))
        if reason in ("ownership or lock", "creator veto"):
            mutation_control(old, new, mutant, prior, failed)
    issuer = step(new, reasons["creator veto"])
    blank = BASE["observed"](new, 0, NOW)
    still = step(new, failed, issuer)
    require(still is issuer and still.penalty(blank, NOW) == 2, "issuer was erased")
    later = BASE["observed"](new, 0, issuer.at+121)
    require(still.penalty(later, issuer.at+121) == 0, "issuer clock extended")
    market = deepcopy(failed)
    market["roster"] = new["MARKET"]
    require(step(new, market, issuer) is issuer and step(new, market) is None, "market record changed")
    # Test only the pure set-addition part of the issuer index. No file-backed code.
    tree = ast.parse(BASE["source"](root, "core/market_history.py"))
    record_fn, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "record_warnings"]
    loop, = [n for n in record_fn.body if isinstance(n, ast.For) and ast.unparse(n.iter) == "tokens"]
    require({ast.unparse(n.func) for n in ast.walk(loop) if isinstance(n, ast.Call)}
            == {"warning", "names.add"}, "unexpected index work")
    index = dict(names=set(), tokens=[BASE["Box"](**reasons["creator veto"]["evidence"])],
                 warning=new["warning"])
    addition = compile(ast.Module([loop], []), "<issuer index set-add only>", "exec")
    exec(addition, index)
    require(index["names"] == {"m0"}, "unverified warning control")
    index["tokens"] = [BASE["observed"](new, i, NOW) for i in range(3)]
    exec(addition, index)
    require(index["names"] == {"m0"}, "lost or invented issuer warning")
    clean1 = review(new, 45, healthy=True, yes=("POSITION_SIZER", "RUG_GUARD"))
    genuine = step(new, ordinary, step(new, clean1))
    require(genuine.repeated and genuine.flow_shortfall, "genuine repeat lost")
    return dict(timeout_shapes=6, unchanged_controls=len(unchanged)+4,
                preserved_reasons=len(reasons), preserved_strong_penalties=2, **observed)


def vars_view(hint):
    # Separate AST loads create separate dataclass types. Compare all fields, including expiry inputs.
    return None if hint is None else {name: getattr(hint, name) for name in hint.__slots__}


def check():
    return verify_candidate(CANDIDATE.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    print(check())
