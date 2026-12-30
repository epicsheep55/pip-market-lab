"""Isolate proposal sorting, callback registration and binding. All inputs are artificial."""
import ast
from dataclasses import replace
from itertools import permutations
from pathlib import Path
import runpy
from textwrap import indent
from types import SimpleNamespace


def branches(path):
    tree = ast.parse(path.read_bytes())
    def method(name):
        node, = [a for a in ast.walk(tree) if isinstance(a, ast.AsyncFunctionDef) and a.name == name]
        return node
    body = method("process").body
    start, = [i for i, n in enumerate(body) if isinstance(n, ast.Assign)
              and ast.unparse(n.targets[0]) == "order"]
    end, = [i for i, n in enumerate(body) if isinstance(n, ast.For)
            and ast.unparse(n.iter) == "zip(order, routed)"]
    assert 0 < end-start < 12
    route, = [n for n in ast.walk(method("_routes")) if isinstance(n, ast.Try)
              and any(isinstance(s, ast.If) and ast.unparse(s.test) == "reference is not None"
                      for s in n.body)]
    selection = route.body[-2:]
    assert ast.unparse(selection[0].test) == "reference is not None"
    assert ast.unparse(selection[1]) == "return await check()"
    def block(nodes):
        return indent("\n".join(ast.unparse(n) for n in nodes), "    ")
    code = ("async def dispatch(self, tokens, reference_inputs):\n" + block(body[start:end+1])
            + "\n    return tokens, reference_checks\n"
            + "async def route(self, token, reference, check):\n" + block(selection))
    return compile(code, "<isolated proposal route branches>", "exec")


def verify(proposal=None):
    if not __debug__:
        raise ValueError("Assertions required")
    base = Path(__file__).resolve().parents[1]
    branch = branches(Path(proposal) if proposal else base.parent / "routing/proposal/core/pipeline.py")
    fixture = runpy.run_path(str(base / "integration.py"))
    e, _, template, plan = fixture["example"]()
    # Rows 0 and 2 deliberately share mint, pool, symbol, price and both clocks.
    inputs = [replace(e["clear_quote"](template, ""), notes=(str(i),)) for i in range(3)]
    proofs = [replace(fixture["snapshot"](c), slot=5000+i) for i, c in enumerate(inputs)]
    outputs = [replace(template, notes=c.notes, return_quote_raw=template.return_quote_raw-i)
               for i, c in enumerate(inputs)]
    book = dict(mode="live", execution="real", protective_stops_active=False, reference_only=True,
                funded=False, connected=False, armed=False, authorized=False, pending=False,
                positions=[], stale=[], halt_until=0)
    self = SimpleNamespace(cycle=8, run_id="synthetic", mode="live", watching=True,
                           issuer_warnings=(), account=SimpleNamespace(voting_snapshot=lambda:book),
                           _reference_window=lambda view, cycle, stopped: view is book and cycle == 8)
    async def gather(*jobs):
        # Complete in the reverse of dispatch order and return results in dispatch order.
        return [await job for job in reversed(jobs)][::-1]

    def measure(c, proof, **kw):
        readings.append((int(c.notes[0]), proof.slot))
        return fixture["U"]["reference_usdc"](c, proof, **kw)

    def bind(guard, token):
        bindings.append(int(token.notes[0]))
        return fixture["R"]["bind_pair"](guard, token)

    env = dict(client=None, book=book, plan=plan, stopped=lambda:False, market=False, deferred=set(),
               quote_time=1000., quote_order=lambda *a, **kw:order, asyncio=SimpleNamespace(gather=gather),
               time=SimpleNamespace(time=lambda:1003., monotonic_ns=lambda:14_000_000_000),
               reference_options=fixture["S"]["reference_options"], reference_usdc=measure,
               preview_market=lambda c,t:True, preview_priced=e["priced"], bind_pair=bind)
    exec(branch, env)
    async def route(client, token, snapshot, *, defer, reference=None):
        assert client is None and not defer and snapshot is book
        i = int(token.notes[0])
        calls.append(i)
        if reference is not None:
            assert reference[0] == 8 and reference[1] is given[i]
        else:
            assert i not in expected
        async def check(**options):
            assert bool(options) == (i in expected)
            if options:
                assert options["reference_guard"](token, options["usdc"]) is True
            return outputs[i]
        return await env["route"](self, token, reference, check)
    self._routes = route
    count = selected = ordinary = collisions = 0
    for order in permutations(range(3)):
        for given, expected in [((proofs[0], None, proofs[2]), {0,2}),
                                ((proofs[0], replace(proofs[1], cycle=7), proofs[2]), {0,2}),
                                (tuple(proofs[:2]), set()), (proofs, set()), ((), set())]:
            readings, bindings, calls = [], [], []
            task = env["dispatch"](self, list(inputs), given)
            try:
                task.send(None)
            except StopIteration as result:
                rows, checks = result.value
            else:
                raise RuntimeError("An isolated stub attempted external work")
            assert calls == list(reversed(order)) and rows == outputs
            assert bindings == [i for i in order if i in expected]
            for i, guard in enumerate(checks):
                if i not in expected:
                    assert guard is None
                    ordinary += 1
                    continue
                readings.clear()
                assert guard(rows[i], 1003., 14_000_000_000) is True
                assert readings and set(readings) == {(i, 5000+i)}
                assert guard(rows[2-i], 1003., 14_000_000_000) is False
                selected += 1
                collisions += 1
            count += 1
    return dict(batches=count, selected_rows=selected, ordinary_none=ordinary,
                sibling_swaps_rejected=collisions)


if __name__ == "__main__":
    print(verify())
