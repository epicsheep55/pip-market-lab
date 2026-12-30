"""Offline enrollment review. Only two pinned, synchronous statement slices use inert stubs."""
import ast
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace as Box


ROOT = Path(__file__).resolve().parents[3]
PINS = {
    "opportunity/discovery/discover.py": "97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c",
    "execution/screen/public_safety.py": "ceee0623ace45761eb628b97aa8680a718efeb8b6d1957b6d76cbad66c3af6c9",
    "robustness/observations/public_observations.py": "6a56de246f8459e4e9c18c816b0e314fae08a356cba31c6ae30113f6478152c8",
    "evidence50/protocol/Protocol.md": "281ac7f9d9c6f324f4a55b1232d7e61abae8be82e54e243eca23ed114fd8990e",
    "evidence50/protocol/controls/schedule.py": "9408ecd6d75b312162c55033071310a511de578f2779dda077fc3d3a0634ecb5",
    "evidence50/field/controls/adapter.py": "e800db6c042e01de5c5e66d69a2fe6b5db969048e71b89db62ac57c61c3a9287",
}
FRAGMENT = "737593416494eb24de45733741076b51e7abf9c0336d855ab51ebe87404d7e17"


def _need(condition):
    if not condition:
        raise ValueError("source or synthetic enrollment differs")


def _extract(tree):
    study = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == "Study")
    body = next(x.body for x in study.body if x.name == "collect")
    def locate(prefix):
        return next(i for i, x in enumerate(body) if ast.unparse(x).startswith(prefix))
    start = locate("if health['state']")
    finish = locate("f.new =")
    preflight = locate("for i, slot in enumerate(first)")
    _need(finish < preflight < locate("for slot, item in tests.items()"))
    fragments = body[start:finish+1] + [body[preflight]]
    fingerprint = ast.dump(ast.Module(body=fragments, type_ignores=[]))
    _need(sha256(fingerprint.encode()).hexdigest() == FRAGMENT)
    # No imports, collection, requests, clocks, dispatch or source module initialization.
    wrapper = ast.parse("def enroll(self,p,health,candidates,final,f):\n"
                        " cycle = {}\n anchor = None\n return start, first, list(tests), results")
    wrapper.body[0].body[2:2] = fragments
    def attempt(client, fence, slot, token, plan, proof, anchor):
        def prepare():
            if proof == "error":
                raise ValueError
            return proof
        return Box(prepare=prepare)
    scope = dict(__builtins__={}, need=_need, sorted=sorted, set=set, int=int, enumerate=enumerate,
                 len=len, range=range, list=list, zip=zip, dict=dict, tuple=tuple, Exception=Exception,
                 REFERENCE=None, amount=int, make_plan=lambda c, profile: c.units, Attempt=attempt,
                 market=lambda c, now: c.valid, time=Box(time=lambda: 0), clocks=lambda: 0,
                 missing=lambda p: None, diagnosis=lambda c: [], elapsed=lambda start, end: 0)
    exec(compile(wrapper, "<pinned enrollment only>", "exec"), scope)
    return scope["enroll"]


def proof(source):
    if type(source) is bytes:
        source = source.decode("utf-8")
    checks = 0
    def check(condition):
        nonlocal checks
        _need(condition)
        checks += 1
    for path, digest in PINS.items():
        check(sha256((ROOT / path).read_bytes()).hexdigest() == digest)
        if not path.startswith("evidence50/"):
            check(digest in source)
    tree = ast.parse(source)
    enroll = _extract(tree)
    text = ast.unparse(tree)
    for term in ("discover.discover(self.client, p, self.seen)", "self.coins = {}",
                 "self.raw = amount(plan)", "self.plan == make_plan(self.c, REFERENCE)",
                 "self.quote.entry_quote_raw == self.raw", "self.issued == 2",
                 "self.valid(t)", "await item.run()"):
        check(term in text)

    def coin(mint, pool, units=500000, valid=True):
        return Box(mint=mint, pair=pool, units=units, valid=valid)
    def decision(i, c, ok=True, reason="ready", macro=True, tape=True):
        return Box(index=i, candidate=c, reason=reason, proof=ok,
                   flags=dict(macro=macro, tape_checked=tape))
    halts = []
    state = Box(coins={}, pools={}, client=None, end=lambda p, why: halts.append((p, why)), info=[])
    def screen(p, coins, final, status="selected", slots=None, ranked=None):
        state.info.append({})
        health = dict(state=status, ranked=len(coins) if ranked is None else ranked,
                      slots=slots if slots is not None else ",".join(str(i+1) for i in range(len(coins))))
        return enroll(state, p, health, coins, final, Box(base=0, open=lambda: True))

    a, b, c = coin(1, 11), coin(2, 12), coin(3, 13)
    enriched = coin(2, 12, 750000)
    rows, first, assigned, reasons = screen(1, [a, b, c], {
        0: decision(0, a, reason="safety_refused"), 1: decision(1, enriched), 2: decision(2, c)})
    check(first == [1, 2, 3] and assigned == [2, 3])
    check(rows[1]["preflight"] is False and rows[2]["amount"] == 750000)
    check(reasons[1]["reason"] == "safety_refused" and rows[3]["preflight"] is True)
    check(screen(2, [], {}, "empty")[:3] == ({}, [], []) and not halts)
    d = coin(4, 14)
    rows, first, assigned, _ = screen(3, [coin(1, 21, 820000), d, b], {0: decision(0, d)})
    check(first == assigned == [2] and [v["coin"] for v in rows.values()] == [1, 4, 2])
    check(rows[1]["preflight"] is None and rows[3]["preflight"] is None)
    for i, ok in enumerate([False, "error", 1], 4):
        x = coin(i+1, i+20)
        rows, _, assigned, reasons = screen(i, [x], {0: decision(0, x, ok)})
        check(not assigned and reasons[1]["reason"] == "common_preflight")
    x, y, z = coin(8, 31), coin(9, 32, valid=False), coin(10, 33)
    rows, _, assigned, reasons = screen(7, [x, y, z], {
        0: decision(0, x, macro=False, tape=False), 1: decision(1, y), 2: decision(2, z)})
    check(assigned == [3] and [v["reason"] for v in reasons.values()] ==
          ["macro_missing", "risk_or_stale", "assigned"])
    check(screen(8, [coin(5, 41), coin(6, 42), coin(7, 43)], {})[1:3] == ([], []))
    x = coin(11, 44)
    check(screen(9, [x], {0: decision(0, x)}, "partial")[2] == [1] and not halts)
    check(screen(10, [coin(12, 45), coin(13, 46)], {}, "partial", "1,3", 3) is None)
    check(halts == [(10, "unknown_original_rank")] and state.info[-1]["unresolved_slots"] == [2])
    check([v["slot"] for v in state.info[-1]["unassigned_observations"]] == [1, 3])
    # Independent terminal cases. No post-halt scheduling in the synthetic sequence above.
    check(screen(1, [], {}, "unknown") is None and halts[-1] == (1, "unknown_screen"))
    for bad in ("2,1", "1,1"):
        try:
            screen(1, [a, b], {}, slots=bad)
        except ValueError:
            check(True)
        else:
            raise ValueError("misordered slots accepted")
    return dict(checks=checks, decision="The first eligible slot remains second after an earlier refusal. "
                "The screened original amount is fixed before dispatch. The plan and entry input must still match.",
                disproof="A complete ranked list can proceed on a partial source screen. A missing rank halts "
                "the entire position before assignment, retaining known slots only in diagnostics.",
                limits="Only reported selections are covered. Synthetic preflights verify ordering and reservation, "
                "without demonstrating complete discovery, actual requests, approvals or market credit.")
