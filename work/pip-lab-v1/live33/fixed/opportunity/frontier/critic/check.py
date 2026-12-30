"""Independent historical bounds and first-reason checks. No application imports."""
import __future__
import ast
from collections import Counter
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
from types import SimpleNamespace as Box

LAB = Path(__file__).resolve().parents[4]
OP = LAB / "operator"
HIST = OP / "trial02"


def pinned(path, digest):
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest
    return raw.decode("utf-8-sig")


def gates():
    src = pinned(HIST / "core/pipeline.py",
        "bdf598b311fb890a9286806c7ff1e0c8b6c8b68cf95a4e6c2e81a6e9041870f1")
    funcs = {n.name: n for n in ast.walk(ast.parse(src))
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    env = {"__builtins__": {"set": set}, "market_session": lambda book: True,
           "REQUIRED": {"SNIPER_EXEC"}, "ENTRY_READY": "ready", "trigger": lambda _: "failed"}
    # Grant the strongest chart preconditions except for reference status.
    part = ast.Module(body=[funcs["chart_blocks_entry"], funcs["deferred_quotes"]], type_ignores=[])
    exec(compile(part, "<two pure conditions>", "exec", flags=__future__.annotations.compiler_flag), env)
    book = dict(mode="live", connected=False, armed=False, reference_only=True,
                positions=[], pending=False, stale=False)
    active = book | dict(connected=True, armed=True, reference_only=False)
    token = Box(source="live", migration_verified=True)
    assert env["chart_blocks_entry"](token, active)
    for b in (book, active | dict(reference_only=True), active | dict(armed=False)):
        assert env["chart_blocks_entry"](token, b) is False
        assert env["deferred_quotes"]([token], b, 1, 1000) == set()
    # Evaluate just the ordered tests in the real route skip chain.
    root, = [n for n in funcs["_routes"].body if isinstance(n, ast.If)
             and ast.unparse(n.test).startswith("rug_issues(")]
    tests = []
    for name in ("safety", "recency", "capacity", "chart", "deferred"):
        tests.append((name, compile(ast.Expression(root.test), "<first reason>", "eval")))
        root = root.orelse[0]
    def first(migration, unsafe=False, sale=True, state=book, defer=False):
        scope = dict(token=Box(source="live", migration_verified=migration), book=state,
                     rug_issues=lambda *_: unsafe, recent_sale=lambda *_: sale,
                     time=Box(time=lambda: 1000), defer=defer, len=len)
        return next((name for name, code in tests if eval(code, env | scope)), "handoff")
    assert first(True, True, False) == first(False, False, False) == "safety"
    assert first(None, False, False) == "recency"
    assert first(True) == first(None) == "handoff"
    # Force defer only to test branch precedence. This does not model the caller's schedule.
    assert first(True, state=active | dict(stale=True), defer=True) == "capacity"
    assert first(True, state=active, defer=True) == "chart"
    assert first(None, state=active, defer=True) == "deferred"
    return first


def possible(n, *counts):
    """All attainable intersection sizes for anonymous margins. No formula."""
    assert type(n) is int and 1 <= n <= 3 and 2 <= len(counts) <= 3
    assert all(type(x) is int and 0 <= x <= n for x in counts)
    fixed = set(range(counts[0]))  # Only relative placement matters.
    groups = [combinations(range(n), k) for k in counts[1:]]
    return {len(fixed.intersection(*parts)) for parts in product(*groups)}


def verify():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    first = gates()
    record = json.loads(pinned(LAB / "field/dataset/Receipt.json",
        "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"))
    assert record["cycles"] == list(range(17738,17750))
    counts, safety_migration, check_migration, safety_report = Counter(), {0}, {0}, {0}
    by_cycle, three_way, ambiguous = {}, {0}, []
    for cycle in record["cycles"]:
        file = f"screens/{cycle}.json"
        row = json.loads(pinned(OP / file, record["files"][file]))
        votes, labels = row["row_counts"], row["label_totals"]
        n, m = votes["matched"], votes["MIGRATION"]
        c = row["counts"]
        checked, reported = c["requested"], c["reports"]
        assert row["cycle"] == cycle and votes["reference"] == sum(labels.values()) == n
        assert n == c["candidates"] == reported + c["omissions"] == checked + row["skipped"]
        assert votes["ballots"] == 12*n and row["projected"]
        assert checked == row["failed"] == labels.get("entry_split_refused", 0)
        assert votes["MACRO_CHIEF"] == row["counts"]["complete"] == 0
        counts.update(labels)
        counts.update(reviews=n, migration=m, rug=votes["RUG_GUARD"], checked=checked, reports=reported)
        # Independently vary report and vote placements within each cycle.
        s = labels.get("safety", 0)
        safety_migration = {k+j for k in safety_migration for j in possible(n, s, m)}
        check_migration = {k+j for k in check_migration for j in possible(n, checked, m)}
        safety_report = {k+j for k in safety_report for j in possible(n, s, reported)}
        feasible = possible(n, s, reported, m)
        by_cycle[cycle] = [min(feasible), max(feasible)]
        three_way = {k+j for k in three_way for j in feasible}
        if len(feasible) > 1:
            assert (n,s,m,reported,checked,votes["RUG_GUARD"]) == (3,2,2,3,1,1)
            ambiguous.append(cycle)
    assert counts == dict(reviews=31, migration=28, rug=9, checked=9, reports=30,
                          safety=21, recency=1, entry_split_refused=9)
    assert safety_migration == set(range(18,22)) and check_migration == set(range(6,10))
    assert safety_report == {20}
    assert three_way == set(range(17,21)) and ambiguous == [17742,17746,17747]
    assert by_cycle[17743] == [2,2]
    worlds = []
    for migration in ((True, True, None), (True, False, True)):
        reasons = [first(x, unsafe=i==0 or (i==1 and x is True), sale=i!=1)
                   for i,x in enumerate(migration)]
        assert reasons == ["safety", "safety", "handoff"] and migration.count(True) == 2
        worlds.append(sum(x is True for x in migration[:2]))
    assert worlds == [2,1]
    return dict(totals=dict(counts), safety_migration=[min(safety_migration),max(safety_migration)],
                safety_report=[min(safety_report),max(safety_report)],
                checked_migration=[min(check_migration),max(check_migration)],
                safety_report_migration=[min(three_way),max(three_way)], by_cycle=by_cycle,
                anonymous_examples=worlds)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
