"""Adverse, offline tests of the local split marker. No application imports."""
from __future__ import annotations
import ast
import asyncio
from collections import deque
import contextvars
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import weakref


HERE = Path(__file__).resolve().parent
FAILED = HERE / "failed.py"
if sha256(FAILED.read_bytes()).hexdigest() != "a816c6487b01b38a21b81a2c95f91c7a5bac46dae0915823d3b8534d6ffd2009":
    raise AssertionError("isolated fixture changed")
base = run_path(str(FAILED))
need, Refusal, Trap = (base[k] for k in ("need", "Refusal", "Trap"))


def marked(tree):
    guards = [node for node in ast.walk(tree) if isinstance(node, ast.If) and
              len(node.body) == 1 and isinstance(node.body[0], ast.Raise) and
              ast.unparse(node.body[0]) == "raise Unavailable('unsupported route split')"]
    need(len(guards) == 1)
    guards[0].body.insert(0, ast.parse(
        "_note_split(step, audited, src == USDC if type(src) is str else None)").body[0])
    return compile(tree, "<single marker>", "exec")


def instrument(note):
    env = base["environment"]()
    env["_note_split"] = note
    exec(marked(base["isolated"]()), env)
    return env["_route"]


def unchanged(note, capture):
    # The inert supplier from the preceding reader experiment counts all calls.
    fixture = HERE.parents[1] / "critic/check.py"
    need(sha256(fixture.read_bytes()).hexdigest() ==
         "1fbd893fe0bf745fb990f46a433660ae2821f3505cf9ff20b51e65b9d1242ee6")
    def setup(program, namespace):
        namespace["_note_split"] = note
        exec(program, namespace)
    runner = run_path(str(fixture), init_globals={"exec": setup})["run"]
    source = ast.parse(base["SOURCE"].read_bytes())
    names = {"_raw", "_route", "_leg", "clear_quote", "enrich_quotes"}
    tree = ast.Module([n for n in source.body if getattr(n, "name", "") in names], type_ignores=[])
    original, observed = compile(tree, "<original reader>", "exec"), marked(tree)
    detail = run_path(str(base["DETAIL"]))["split_detail"]
    for name, starts, code in (("bad_basis", 1, "entry_candidate_malformed"),
                               ("alternatives", 1, "entry_candidate_alternatives_other"),
                               ("exit_basis", 2, "exit_candidate_malformed"), ("control", 2, None)):
        before = runner(original, name, detail)
        with capture() as event:
            after = runner(observed, name, detail)
        need(before == after and after[1] == starts and event == ([code] if code else []))


def concurrent(capture, route):
    # asyncio.Task needs only callbacks here. No event-loop transports are opened.
    class Queue:
        def get_debug(self):
            return False

        def call_soon(self, callback, *args, context=None):
            queue.append((context, callback, args))

    async def worker(bps, choices):
        with capture() as events:
            attempt(route, base["sample"](bps, choices))
            await asyncio.sleep(0)  # yield to the other task
        return events

    queue, loop = deque(), Queue()
    with capture() as parent:
        first = asyncio.Task(worker(0, []), loop=loop)
        second = asyncio.Task(worker(10000, [None]*3), loop=loop)
        while queue:
            context, callback, args = queue.popleft()
            context.run(callback, *args)
    need(first.result() == ["entry_candidate_bad_bps"])
    need(second.result() == ["entry_candidate_alternatives3"] and parent == [])


def attempt(route, args, failure=None):
    original = vars(args[0]).copy()
    try:
        route(*args)
    except Exception as exc:
        if failure is None:
            need(type(exc) is Refusal and exc.args == (base["MESSAGE"],))
        elif isinstance(failure, type):
            need(type(exc) is failure)
        else:
            need(exc is failure)
    else:
        need(failure is False)
    need(original == vars(args[0]))


class WrongStep(dict):
    def get(self, *args):
        raise RuntimeError("synthetic private marker")

    __getitem__ = __contains__ = get


class WrongList(list):
    def __len__(self):
        raise RuntimeError("synthetic private marker")


def anonymous_marker(capture, route):
    # No leaks through the event list or the retained context on a real branch hit.
    trap = Trap(RuntimeError("synthetic private marker"))
    with capture() as events:
        need(events == [])
        attempt(route, base["sample"](10000, [trap, trap, trap]))
        need(trap.comparisons == trap.formats == 0)
    need(events == ["entry_candidate_alternatives3"] and type(events[0]) is str)
    return events, weakref.ref(trap)


def contexts(capture, route, note, var):
    # Two independently copied task contexts. Interleave their calls explicitly,
    # keeping this test synchronous and entirely transport-free.
    def worker(alternative):
        with capture() as seen:
            yield seen
            attempt(route, base["sample"](0, alternative))
            yield var.get()
        yield seen

    before = var.get()
    with capture() as root:
        ctx_a, ctx_b = contextvars.copy_context(), contextvars.copy_context()
        a, b = worker(None), worker([1, 2, 3])
        need(ctx_a.run(next, a) == ctx_b.run(next, b) == [])
        need(ctx_b.run(next, b) == "entry_candidate_both3")
        need(ctx_a.run(next, a) == "entry_candidate_bad_bps")
        need(ctx_b.run(next, b) == ["entry_candidate_both3"])
        need(ctx_a.run(next, a) == ["entry_candidate_bad_bps"])
        need(var.get() == "")
        # A child that neglects its own capture cannot write into the parent.
        ctx_a.run(note, {"bps": 0}, False, False)
        need(var.get() == "")
        note({"bps": None}, True, False)
        sentinel = RuntimeError("synthetic private marker")
        try:
            with capture() as nested:
                note({"bps": -1}, False, True)
                raise sentinel
        except RuntimeError as exc:
            need(exc is sentinel and nested == ["entry_bridge_bad_bps"])
        need(var.get() == "exit_candidate_malformed")
        note({"bps": 0}, True, True)  # protect first hit
    need(root == ["exit_candidate_malformed"] and var.get() is before)
    with capture() as fresh:
        attempt(route, base["sample"](10000, []), False)
    need(fresh == [] and var.get() is before)


def check():
    base["check"]()
    cause = run_path(str(HERE.parent / "cause.py"))
    note, capture, var = (cause[k] for k in ("_note_split", "capture_split", "_split_seen"))
    route = instrument(note)
    contexts(capture, route, note, var)
    concurrent(capture, route)
    unchanged(note, capture)
    emitted, token = anonymous_marker(capture, route)
    need(token() is None and len(emitted) == 1)

    trap = Trap(Refusal(base["MESSAGE"]))
    with capture() as collision:
        attempt(route, base["sample"](10000, trap), trap.failure)
    need(collision == [] and trap.comparisons == 1 and trap.formats == 0)
    with capture() as missing:
        args = base["sample"](10000, [1, 2, 3])
        del args[1]["routePlan"][0]["bps"]
        attempt(route, args, KeyError)
    need(missing == [])

    # Both bare directions. A same-value independent string must not flip the side.
    for entry in (True, False):
        candidate, data, *_ = base["sample"](0, [trap]*3)
        src, dst = ("".join(["u", "nit"]), "sample") if entry else ("sample", "unit")
        need(not entry or src is not route.__globals__["USDC"])
        data["routePlan"][0]["swapInfo"].update(inputMint=src, outputMint=dst)
        try:
            with capture() as observed:
                route(candidate, data, src, dst, 1, 1)
        except Refusal as exc:
            need(exc.args == (base["MESSAGE"],))
        else:
            raise AssertionError("original exception suppressed")
        need(observed == [("entry" if entry else "exit") + "_candidate_both3"])

    cases = (
        (WrongStep(bps=None), "unknown"), ({trap_key(): 1, "bps": 0}, "unknown"),
        ({}, "unknown"), ({"bps": 0}, "bad_bps"), ({"bps": 10001}, "bad_bps"),
        ({"bps": True}, "malformed"), ({"bps": trap}, "malformed"),
        ({"bps": 1, "candidateSwaps": WrongList([trap])}, "malformed"),
        ({"bps": 0, "candidateSwaps": trap}, "malformed"),
        ({"bps": 1, "candidateSwaps": [trap]}, "alternatives_other"),
        ({"bps": 1, "candidateSwaps": [trap]*3}, "alternatives3"),
        ({"bps": -1, "candidateSwaps": [trap]*2}, "both_other"),
        ({"bps": -1, "candidateSwaps": [trap]*3}, "both3"),
    )
    signals = set()
    for audited in (True, False, trap):
        for entry in (True, False, trap):
            for step, expected in cases:
                label = "unknown"
                if type(audited) is bool and type(entry) is bool:
                    label = ("entry_" if entry else "exit_") + (
                        "candidate_" if audited else "bridge_") + expected
                code = cause["_split_code"](step, audited, entry)
                need(type(code) is str and code == label)
                with capture() as event:
                    note(step, audited, entry)
                need(event == [label] and type(event[0]) is str)
                signals.add(code)
    need(len(signals) == 29 and trap.comparisons == 1 and trap.formats == 0)
    # An observer implementation failure must not hide the route's refusal.
    def broken(*_):
        raise RuntimeError("synthetic private marker")
    original = note.__globals__["_split_code"]
    try:
        note.__globals__["_split_code"] = broken
        with capture() as failed_observer:
            attempt(route, base["sample"](None, []))
        need(failed_observer == [])
    finally:
        note.__globals__["_split_code"] = original
    return dict(allowlisted_codes=len(signals), helper_cases=9*len(cases), copied_contexts=2,
                interleaved_tasks=2, unchanged_reader_cases=4, added_supplier_calls=0,
                wrong_label_events=len(collision), missing_basis_events=len(missing),
                hostile_formats=trap.formats, orientation_checks=2, raw_objects_retained=0,
                suppressed_route_refusals=0, provider_calls=0)


class trap_key:
    def __hash__(self):
        return hash("candidateSwaps")

    def __eq__(self, other):
        raise RuntimeError("synthetic private marker")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))

