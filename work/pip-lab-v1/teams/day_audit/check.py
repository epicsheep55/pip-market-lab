"""In-memory PIP-60 cross-check. No scanner or app imports and no real review files."""
import ast
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import re
from runpy import run_path
import sys
from types import SimpleNamespace as NS

assert __debug__ and sys.version_info[:2] == (3, 12)
HOME = Path(__file__).resolve().parent
SEAL = "ee1cb3feacf565bbe92c9d052a69bd935ed00fbe30da919ebf3361a724abaf5b"
COLLECT = "35a1e437362c799f98a8119c480caad9cc86834c2640a98d7c447272a57c1dc3"
PRIOR = "97d5ae800312055894e70cdb589f20a15552b12fbc65916f6c363e17a3df83bb"
PIN = "a" * 64


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def locked(path, pin):
    assert path == path.resolve()
    raw = path.read_bytes()
    assert digest(raw) == pin
    return raw


for name, pin in json.loads(locked(HOME / "Seal.json", SEAL))["files"].items():
    locked(HOME / name, pin)
S = NS(**run_path(str(HOME / "synthetic.py")))
A = S.A
O = NS(**run_path(str(HOME / "verify.py")))
RAW = locked(S.LAB / "day/collect.py", COLLECT)
INTACT = locked(HOME / "prior-functions.txt", PRIOR)


class Memory:
    def __init__(self, store, key=""):
        self.store, self.key = store, key
        self.name = key.split("/")[-1]

    def __truediv__(self, label):
        return Memory(self.store, self.key + "/" + label)

    def exists(self):
        return self.key in self.store


def harness(old=False):
    memory = {"/teams/gate_causes/Frozen.json": S.pinned("teams/gate_causes/Frozen.json"),
              "/visits/Design.json": S.pinned("visits/Design.json")}
    lab = Memory(memory)
    gate = NS(**{k: v for k, v in vars(S.F).items() if not k.startswith("_")})
    reader = NS(**{k: v for k, v in vars(S.V).items() if not k.startswith("_")})
    reader.INTERVALS = list(A.WINDOWS[:5])
    read_method = json.loads(memory["/visits/Design.json"])["plan"]
    classify_method = json.loads(memory["/teams/gate_causes/Frozen.json"])["design"]
    reader.design = lambda: read_method
    gate.manifest = lambda: classify_method
    state = NS(now=A.EDGES[-1] + 31, memory=memory, inputs=0, writes=[], design_checks=0, gate=gate, reader=reader)
    def design_ok(pin):
        assert pin == PIN
        state.design_checks += 1
    def write(name, content):
        key = "/day/" + name
        payload = S.V.enc(content) + b"\n"
        assert key not in memory or memory[key] == payload
        memory[key] = payload
        state.writes.append(key)
        return digest(payload)
    def read_synthetic(left, right):
        state.inputs += 1
        assert (left, right) in A.WINDOWS[5:]
        return S.prepare(state.synthetic), Counter()
    gate.visits = lambda: NS(parse=None, source=read_synthetic)
    scope = dict(reader=reader, gate=gate, Counter=Counter, re=re, hashlib=hashlib, json=json, LAB=lab,
                 DAY=lab / "day", G=lab / "teams/gate_causes", time=NS(time=lambda: state.now),
                 blob=lambda p: memory[p.key], design_ok=design_ok, write=write, print=lambda *a, **k: None,
                 periods=list(A.WINDOWS))
    methods = set("check sha confirmed guard fixed_only validate compute take window total aggregate".split())
    names = set("ORIGINAL CLASS CODE START periods".split())
    chosen = []
    for node in ast.parse(INTACT if old else RAW).body:
        if isinstance(node, ast.FunctionDef) and node.name in methods:
            chosen.append(node)
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in names:
            chosen.append(node)
        if isinstance(node, ast.For):
            assert "periods.append" in ast.unparse(node)
            chosen.append(node)
    exec(compile(ast.Module(chosen, []), "synthetic-collect", "exec"), scope)
    assert tuple(scope["periods"]) == A.WINDOWS
    return NS(**scope), state


def put_sources(pairs):
    method, state = harness()
    controls = []
    for i, pair in enumerate(pairs):
        if pair is None:
            controls.append("missing")
            continue
        v, f = pair
        if i < 5:
            a = S.V.enc(dict(pin=method.ORIGINAL, summary=v)) + b"\n"
            state.memory[f"/visits/window-{i}.json"] = a
            b = S.V.enc(dict(source=digest(a), method=method.CLASS, index=i, counts=f)) + b"\n"
            state.memory[f"/gate/window-{i}.json"] = b
            controls.append(digest(a) + "/" + digest(b))
        else:
            payload = S.V.enc(dict(period=i, pin=PIN, visits=v, counts=f)) + b"\n"
            state.memory[f"/day/reviews-{i:02}.json"] = payload
            controls.append(digest(payload))
    return method, state, controls


def operator(pairs):
    method, state, ids = put_sources(pairs)
    release = method.aggregate(PIN, ids, record=True)
    assert state.inputs == 0 and state.writes == [f"/day/Summary-{len(pairs)}.json"]
    assert release == json.loads(state.memory[state.writes[0]])
    assert O.verify(release, pairs)
    return release


def samples():
    normal = [S.ordinary(i) for i in range(14)]
    mixed = list(normal)
    mixed[2] = None
    mixed[3] = S.release(3, [])
    mixed[4] = S.ordinary(4, bad_history=True)
    mixed[5] = S.ordinary(5, issue={"reference_or_other": 4})
    mixed[6] = S.ordinary(6, issue={"invalid_evidence": 1})
    a, b = A.WINDOWS[7]
    mixed[7] = S.release(7, [S.event(t, i + 1, S.ROLES) for i, t in enumerate(range(a, b, 180))] +
                         [S.event(a - 1, 700, set(), pool=2), S.event(a, 700, set(), pool=2)])
    return normal, mixed


def examples(normal, mixed):
    base = operator(normal)
    assert base["complete"]["totals"]["rows"] == 477 and base["complete"]["regular"] == 14
    combined = operator(mixed)
    assert combined["complete"]["regular"] == 9
    assert combined["complete"]["empty"] == 1 and combined["complete"]["observed_seconds"] == 80400
    empty = [S.release(i, []) for i in range(14)]
    for data in (normal[:5], mixed[:5], empty, empty[:5], [None] * 14, [None] * 5):
        operator(data)
    prior, _ = harness(True)
    revised, _ = harness()
    a = A.WINDOWS[5][0]
    events = [S.event(a, 1, S.ROLES - S.F.ROUTE),
              S.event(a + 1, 2, S.ROLES - S.F.ROUTE - {A.GATE}, same=3),
              S.event(a + 2, 3, S.ROLES - S.F.ROUTE - {A.GATE}, same=0)]
    pair = S.release(5, events)
    assert prior.window(5, *pair)["totals"]["all_three_no"] == 2
    fixed = revised.window(5, *pair)
    O.same(fixed, O.window(5, pair), "route control")
    assert [fixed["totals"][k] for k in ("route_three_no", "gate_three_no", "gate_same_three")] == [3, 2, 1]
    return dict(publications_checked=8, old_three_route_field=2, all_three_no=3, with_gate_no=2,
                identical_to_gate=1, reused_without_reads=True, mixed_available_seconds=80400, mixed_regular=9,
                mixed_empty=1, no_releases_total=None)


def guard_checks():
    method, state = harness()
    method.guard()
    rejected = 0
    # Only manifest metadata. Never open any application files or call the actual manifest builder.
    for tree in (state.gate.manifest(), state.reader.design()):
        for name, value in tree["sources"].items():
            tree["sources"][name] = "0" * 64
            assert S.refuses(method.guard)
            tree["sources"][name] = value
            rejected += 1
    method.guard()
    assert method.ORIGINAL == S.PINS["visits/Design.json"] and method.CLASS == S.PINS["teams/gate_causes/Frozen.json"]
    assert method.CODE == S.PINS["teams/gate_causes/classifier.py"]
    return rejected


def check_receipts(normal):
    method, state, ids = put_sources(normal)
    n = 0
    for i in range(14):
        altered = ids.copy()
        altered[i] = "missing"
        assert S.refuses(lambda: method.aggregate(PIN, altered))
        n += 1
        for j in range(2 if i < 5 else 1):
            altered = ids.copy()
            tokens = ids[i].split("/")
            tokens[j] = "0" * 64
            altered[i] = "/".join(tokens)
            assert S.refuses(lambda: method.aggregate(PIN, altered))
            n += 1
    for i, key, value in [(0, "source", "0" * 64), (1, "method", "0" * 64), (2, "index", 4),
                          (3, "counts", {"verification_failed": 1}), (5, "period", 8), (7, "pin", "wrong")]:
        altered = ids.copy()
        name = f"/gate/window-{i}.json" if i < 5 else f"/day/reviews-{i:02}.json"
        original = state.memory[name]
        payload = json.loads(original)
        payload[key] = value
        state.memory[name] = S.V.enc(payload) + b"\n"
        altered[i] = (ids[i].split("/")[0] + "/" if i < 5 else "") + digest(state.memory[name])
        assert S.refuses(lambda: method.aggregate(PIN, altered))
        state.memory[name] = original
        n += 1
    assert state.inputs == 0 and not state.writes
    return n


def fresh_windows():
    method, state = harness()
    for i in range(5):
        assert S.refuses(lambda: method.take(i, PIN))
    assert not state.inputs
    for i in range(5, 14):
        a, b = A.WINDOWS[i]
        state.synthetic = [S.event(x, j + 1, S.MASKS[j % len(S.MASKS)], approved=j % 8 == 2,
                                   reason="immediate_loss" if j % 5 else "unknown") for j, x in enumerate(range(a, b, 180))]
        state.now = b + 29.99
        assert S.refuses(lambda: method.take(i, PIN))
        state.now = b + 30
        method.take(i, PIN)
        saved = json.loads(state.memory[state.writes[-1]])
        assert (saved["visits"], saved["counts"]) == S.release(i, state.synthetic)
        O.same(method.window(i, saved["visits"], saved["counts"]), O.window(i, S.release(i, state.synthetic)), "single")
        assert S.refuses(lambda: method.take(i, PIN))
    assert len(state.writes) == state.inputs == 9
    return dict(new_periods=9, in_memory_source_calls=9, old_periods_rejected=5, too_early_rejected=9, repeats_rejected=9)


def availability(mixed):
    # Verify each individual window first. Then isolate the total calculator for 2**14 availability patterns.
    method, _ = harness()
    mixed[2] = S.ordinary(2)
    checked = [O.window(i, p) for i, p in enumerate(mixed)]
    for i, pair in enumerate(mixed):
        O.same(method.window(i, *pair), checked[i], "period")
    method.total.__globals__["window"] = lambda i, *p: checked[i]
    for mask in range(1 << 14):
        sample = [p if mask & (1 << i) else None for i, p in enumerate(mixed)]
        got = method.total(sample)
        included = [i for i, p in enumerate(sample) if p is not None]
        skipped = [i for i, p in enumerate(sample) if p is None]
        assert got["missing"] == skipped and got["recorded"] == len(included)
        assert got["observed_seconds"] == 85800 - sum(A.WINDOWS[i][1] - A.WINDOWS[i][0] for i in skipped)
        assert got["regular"] == len(set(included) - {3, 4, 6, 7})
        assert got["empty"] == int(3 in included)
        assert [w["index"] for w in got["windows"]] == included
        if included:
            for k in ("rows", "gate_no", "gate_yes", "ten", "required", "approved", "verified", "route_three_no"):
                assert got["totals"][k] == sum(checked[i]["totals"][k] for i in included)
        else:
            assert got["totals"] is None and got["best"] is None and got["longest_bound"] is None
    return 1 << 14


def ballots():
    """Exhaust 12-voter masks, rotating labels independently to test the counts only."""
    a, _ = A.WINDOWS[5]
    names = sorted(S.ROLES)
    reasons = sorted(A.CAUSES - {"positive"})
    quotes = sorted(A.QUOTES)
    synthetic = []
    rejected = 0
    for mask in range(1 << len(names)):
        yes = {name for j, name in enumerate(names) if mask & (1 << j)}
        label = reasons[rejected % len(reasons)]
        fee = sorted(A.FEES)[rejected // len(reasons) % 4]
        denied = A.GATE not in yes
        same = len(S.F.ROUTE - yes) if denied and rejected % 3 == 0 else 0
        synthetic.append(S.event(a + mask, mask + 1, yes, pool=mask, approved=len(yes) == 12, reason=label,
                                 fee=fee, quote=quotes[mask % len(quotes)], same=same))
        rejected += int(denied)
    pair = S.release(5, synthetic)
    method, _ = harness()
    result = method.window(5, *pair)
    O.same(result, O.window(5, pair), "all masks")
    totals = result["totals"]
    assert (totals["rows"], totals["gate_yes"], totals["gate_no"], totals["both"]) == (4096, 2048, 2048, 1024)
    assert (totals["ten"], totals["required"], totals["approved"]) == (79, 11, 1)
    assert (totals["other_required"], totals["other_ten"]) == (16, 5)
    assert (totals["route_three_no"], totals["gate_three_no"]) == (512, 256)
    assert set(result["causes"]) == A.CAUSES and set(pair[1]["all"]["quote_state"]) == A.QUOTES
    assert A.FEES <= pair[1]["all"]["by_cause"]["immediate_loss"].keys()
    return dict(masks=4096, cause_labels=len(A.CAUSES), quote_labels=len(A.QUOTES), cost_labels=len(A.FEES),
                at_least_ten=79, all_required_and_ten=11, synthetic_approval_flags=1,
                gate_only_no=16, gate_only_no_at_ten=5, three_route_no=512, with_gate_no=256)


if __name__ == "__main__":
    normal, mixed = samples()
    print(json.dumps(dict(scope="Synthetic releases only", collector_sha256=COLLECT, oracle_sha256=SEAL,
                         reports=examples(normal, mixed), source_digest_changes_rejected=guard_checks(),
                         bad_receipts_rejected=check_receipts(normal), chronology=fresh_windows(),
                         availability_masks=availability(mixed), ballots=ballots()), indent=2, sort_keys=True))
