"""Three-row synthetic replay of the proposed registration loop and pair binding.

Only the two pinned Pipeline fragments execute. The room checks, reader and
owner state below are artificial. No ballots, live account, disk status or
external service are consulted.
"""
import asyncio
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Row

HERE = Path(__file__).resolve().parent
PIPELINE = "617848dabbcc18ade1f42f8771e012c7ba5b50df305e52002235238b9542cc67"
PINS = {
    "registration_window.txt": "2735a9b5c3456eb861a66d37ff179490af5084d64cc59b10763ba5065d98e2a2",
    "registration_loop.txt": "64a1db3615867882fb849c73f3e6706b112c7f90234abda360c256ea9e7af3b0",
    "registration_selector.txt": "355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12",
    "registration_pair.txt": "752438ca6a201916a83621086ad9e605350414d74410f94b0e980ba3f3d7249c",
    "rate_current.txt": "37c09ff4f18595e576ad2f1419bc95fb6af028cb4388d853d9a9ceeda8697db4",
}
ORDER = (2, 0, 1)
NOW, TICK, CYCLE = 1_700_000_000, 50_000_000_000, 4


def sources():
    saved = {k: (HERE / k).read_bytes() for k in PINS}
    for name, digest in PINS.items():
        assert sha256(saved[name]).hexdigest() == digest
    proposal = HERE.parents[1] / "routing/proposal/core/pipeline.py"
    if proposal.is_file():
        src = proposal.read_bytes()
        if sha256(src).hexdigest() == PIPELINE:
            lines = src.splitlines(keepends=True)
            assert b"".join(lines[492:569]) == saved["registration_window.txt"]
            assert b"".join(lines[670:695]) == saved["registration_loop.txt"]
    body = (b"class Fixture:\n" + saved["registration_window.txt"] +
            b"\n    async def exercise(self, client, tokens, book, reference_inputs, order, deferred, stopped):\n" +
            saved["registration_loop.txt"] +
            b"\n        return tokens, reference_checks\n")
    return compile(body, "pinned-registration", "exec")


def fixture(i):
    return Row(index=i, source="live", dex_id="pumpswap", token_program="SPL",
               mint="test" + str(i), pair="pair" + str(i), quote_mint="USDC",
               mint_decimals=6, price=.05, mint_check="verified", contract_safe=True,
               migration_verified=True, migration_source="Solana finalized · PumpSwap",
               observed_at=NOW - 10, migration_at=NOW - 10)


async def trial(fragment, selector, rates, binding, case, allowed):
    rows = [fixture(i) for i in range(3)]
    book = dict(mode="live", execution="real", funded=True, connected=False, pending=False,
                reference_only=True, armed=False, authorized=False, protective_stops_active=False,
                positions=[], stale=[], halt_until=0, usdc_price=.999)
    if case == "active":
        book.update(connected=True, armed=True, authorized=True, reference_only=False)
    if case == "pending":
        book.update(pending=True)
    state = [deepcopy(book)]
    registrations, calls, finishes, fixed, pairings, errors = [], [], [], [], [], []
    stamp = rates["Stamp"](NOW, TICK, 0, 0)
    proofs = tuple(rates["capture"](c, cycle=CYCLE, slot=1000, block=1000, raw_usdc=Decimal("1"),
                                    price_clock=stamp, mint_clock=stamp) for c in rows)
    assert all(proofs)
    if case == "swapped":
        proofs = proofs[2], proofs[1], proofs[0]
    if case == "missing":
        proofs = None, proofs[1], None

    def observe(book, c, amount, **opts):
        register = opts["on_selected"]
        def trace(guard):
            registrations.append(c.index)
            register(guard)
        return selector["reference_options"](book, c, amount, **(opts | {"on_selected": trace}))

    def bind(guard, c):
        pairings.append(c.index)
        return binding(guard, c)

    async def reader(client, c, plan, **opts):
        i = c.index
        calls.append(i)
        if "reference_guard" in opts:
            assert opts["reference_guard"](c, opts["usdc"]) is True
            fixed.append(i)
        for _ in range((2, 0, 1)[i]):
            await asyncio.sleep(0)
        finishes.append(i)
        return Row(**vars(c), quote_pool=c.pair, quote_mint_in_scope=True,
                   quote_full=True, quote_status="verified", quote_at=NOW,
                   exit_quote_at=NOW, entry_quote_raw=750000, tokens_quote_raw=50000 + i,
                   return_quote_raw=730000 + i, impact_pct=.01, quote_usdc_price=1.)

    def denied(c, reason):
        errors.append(c.index)
        return c

    def synthetic_import(name, *_):
        assert name == "live.tokens"
        return Row(USDC="USDC")

    # No installed imports, actual readers, status files or clock calls.
    import builtins
    env = dict(__builtins__={**vars(builtins), "__import__": synthetic_import},
               Candidate=Row, asyncio=asyncio, time=Row(time=lambda: NOW, monotonic_ns=lambda: TICK),
               disconnected=selector["disconnected"], reference_options=observe,
               reference_usdc=rates["reference_usdc"], _idle_status=lambda *_: True,
               preview_market=lambda c, *_: case != "denied",
               preview_priced=lambda c, *_: case != "mixed" or c.index != 1,
               recent_sale=lambda *_: True, chart_blocks_entry=lambda *_: False,
               rug_issues=lambda c, *_: case == "safety" and c.index == 0,
               make_plan=lambda *_: Row(amount=.75), fee_room=lambda *_: False,
               market_session=lambda *_: False, enrich_quotes=reader,
               clear_quote=denied, bind_pair=bind)
    exec(fragment, env)
    owner = env["Fixture"]()
    owner.mode, owner.watching, owner.cycle = "live", True, CYCLE
    owner.run_id, owner.dir = "test", Path("test-label")
    owner.status = dict(cycle=CYCLE - 1, reserved_cycle=CYCLE, phase="scanning", run_id="test")
    owner.account = Row(voting_snapshot=lambda: deepcopy(state[0]))
    out, checks = await owner.exercise(object(), rows, book, proofs, ORDER, set(), lambda: False)
    assert [c.index for c in out] == [0, 1, 2]
    expected = [i for i in ORDER if i in allowed]
    assert registrations == pairings == fixed == expected, (case, registrations, pairings, fixed)
    assert [i for i, fn in enumerate(checks) if fn is not None] == sorted(allowed)
    assert errors == ([0] if case == "safety" else []), (case, errors)
    assert calls == [i for i in ORDER if i not in errors]
    assert finishes == [i for i in (1, 2, 0) if i not in errors], (case, finishes)
    for i in allowed:
        fn = checks[i]
        assert fn(deepcopy(out[i]), NOW, TICK) is True
        for j in range(3):
            if i != j:
                assert fn(out[j], NOW, TICK) is False
        altered = deepcopy(out[i])
        altered.return_quote_raw += 1
        assert fn(altered, NOW, TICK) is False
        state[0] = book | {"pending": 0}
        assert fn(out[i], NOW, TICK) is False
        state[0] = deepcopy(book)
        owner.cycle = CYCLE + 1
        assert fn(out[i], NOW, TICK) is False
        owner.cycle = CYCLE
    return dict(registered=registrations, bound=sorted(allowed), completions=finishes)


def verify():
    fragment = sources()
    selector, rates, pair = [runpy.run_path(str(HERE / file)) for file in
                             ("registration_selector.txt", "rate_current.txt", "registration_pair.txt")]
    async def run():
        cases = {"all": (0, 1, 2), "mixed": (0, 2), "active": (), "pending": (), "denied": (),
                 "swapped": (1,), "missing": (1,), "safety": (1, 2)}
        return {case: await trial(fragment, selector, rates, pair["bind_pair"], case, allowed)
                for case, allowed in cases.items()}
    return dict(pipeline=PIPELINE, selector=PINS["registration_selector.txt"], order=list(ORDER),
                cases=asyncio.run(run()), synthetic_only=True, external_requests=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
