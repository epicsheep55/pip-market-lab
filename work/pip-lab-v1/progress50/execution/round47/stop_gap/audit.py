"""PIP-389. Integer millisecond inequalities, two hypothetical concurrent candidates."""
import ast
from hashlib import sha256
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[3] / "steps/screen"
PINS = {
    "before": ("2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
               "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"),
    "strict": ("b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
               "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b"),
}
GAP, LEG, BATCH, RTT = 2100, 4500, 20000, 100


def _pins():
    for version, pins in PINS.items():
        parsed = []
        for name, digest in zip(("entry_quotes.py", "market_checks.py"), pins, strict=True):
            p = SOURCE / version / "data" / name
            assert p.resolve() == p
            raw = p.read_bytes()
            assert sha256(raw).hexdigest() == digest
            parsed.append(ast.parse(raw))
        order, market = parsed
        constants = {n.targets[0].id: ast.literal_eval(n.value) for n in order.body
                     if isinstance(n, ast.Assign) and ast.unparse(n.targets[0])
                     in ("_GAP", "_LEG_SECONDS", "_BATCH_SECONDS")}
        assert constants == {"_GAP": GAP/1000, "_LEG_SECONDS": LEG/1000, "_BATCH_SECONDS": BATCH/1000}
        functions = {n.name: ast.unparse(n) for n in order.body if isinstance(n, ast.AsyncFunctionDef)}
        pair, leg = functions["enrich_quotes"], functions["_leg"]
        assert pair.index("deadline = time.monotonic() + _BATCH_SECONDS") < pair.index(
            "async with asyncio.timeout(_BATCH_SECONDS), pace.lock:") < pair.index("await _leg(")
        assert "at <= back_at <= now <= at + 12" in pair
        assert leg.index("time.monotonic() < _COOL.get(") < leg.index("wait = pace.due - time.monotonic()")
        assert leg.index("await asyncio.sleep(wait)") < leg.index("pace.due = time.monotonic() + _GAP")
        assert "start = max(now, pace.due)" in leg
        assert "alternate or now < pace.next_alternate or start + (2 if entry is None else 1) * _LEG_SECONDS > deadline" in leg
        assert "latest_age = 12 - (start - now) - _LEG_SECONDS" in leg
        assert leg.index("pace.next_alternate = now + _BATCH_SECONDS") < leg.index("return await _leg(")
        if version == "strict":
            assert leg.index("_screen_metadata(") < leg.index("start = max(now, pace.due)")
            assert leg.rindex("_screen_metadata(") > leg.index("return await _leg(")
        else:
            assert "_screen_metadata(" not in leg
        request, = [ast.unparse(n) for n in market.body if getattr(n, "name", "") == "_request"]
        assert request.index("time.monotonic() < state.get(parsed.host, 0)") < request.index("asyncio.timeout(4.5)")
        assert "min(86400, max(10, delay))" in request


def _retry(now, due, next_alternate, *, sale_age=None, deadline=BATCH):
    """Assume eligible first mismatch and passing impact, fees and all non-time checks."""
    start = max(now, due)
    if now < next_alternate or start + (2 if sale_age is None else 1)*LEG > deadline:
        return False
    return sale_age is None or 0 <= sale_age <= 12000 - (start-now) - LEG


def _start(now, due, host_until, rechecked_until):
    # Host cooldown rejects at the leg gate. It does not reschedule the request.
    if now < host_until:
        return None
    start = max(now, due)
    return start if start >= rechecked_until and start < BATCH else None


def _owner(strict, a_mismatch, prior, lock=0):
    """A's first reply has conflicting optional metadata. B's first reply is a clean mismatch.

    Both queue at t=0. The same client admits A first. Every response takes 100ms.
    Every permitted retry and sale has a valid fixed reply. No HTTP cooldown.
    """
    a_end, a_due = lock + RTT, lock + GAP
    if strict:
        # Conflict blocks A before either retry reservation or the ordinary sale request.
        b_start = a_due
    elif a_mismatch and _retry(a_end, a_due, prior):
        # The reservation lasts until mismatch + 20s, past B's common deadline.
        b_start = lock + 3*GAP
        assert b_start + RTT < a_end + BATCH and b_start + RTT < BATCH
        assert not _retry(b_start + RTT, b_start + GAP, a_end + BATCH)
        return "A"
    else:
        # A either stopped at the mismatch or completed a normal sale.
        b_start = lock + (1 if a_mismatch else 2)*GAP
    if not _retry(b_start + RTT, b_start + GAP, prior):
        return "none"
    assert b_start + 2*GAP + RTT < BATCH and GAP + RTT <= 12000
    return "B"


def check():
    _pins()
    assert _start(0, GAP, 1, 1) is None
    assert _start(0, GAP, 0, GAP) == GAP
    assert _start(0, GAP, 0, GAP+1) is None
    assert _start(3100, GAP, 0, 0) == 3100
    assert _retry(9000, 11000, 9000) and not _retry(9000, 11001, 9000)
    assert not _retry(9000, 11000, 9001)
    assert _retry(13500, 15500, 0, sale_age=5500)
    assert not _retry(13500, 15501, 0, sale_age=5499)
    assert not _retry(13500, 15500, 0, sale_age=5501)
    # Boundary outcomes are the owner under (before, strict). No account or trade outcomes.
    boundaries = {
        "a_mismatch_prior": [(99, "A", "B"), (100, "A", "B"), (101, "B", "B"),
                             (2200, "B", "B"), (2201, "none", "none")],
        "a_ordinary_prior": [(2200, "B", "B"), (2201, "B", "none"), (3000, "B", "none"),
                            (4300, "B", "none"), (4301, "none", "none")],
        "a_ordinary_lock": [(4700, "B", "B"), (4701, "none", "B"),
                           (6800, "none", "B"), (6801, "none", "none")],
    }
    for kind, cases in boundaries.items():
        for value, before, strict in cases:
            lock = value if kind.endswith("lock") else 0
            prior = value if kind.endswith("prior") else 0
            pair = tuple(_owner(changed, kind == "a_mismatch_prior", prior, lock) for changed in (False, True))
            assert pair == (before, strict), (kind, value, pair)
    return dict(source_files=4, timing_checks=10, paired_scenarios=sum(map(len, boundaries.values())),
                units="ms", gap=GAP, response=RTT, leg_timeout=LEG, common_budget=BATCH,
                buy_retry_latest_start=11000, sale_retry_latest_start=15500,
                sale_retry_age_plus_wait_max=7500, b_mismatch_early=2200, b_mismatch_late=4300,
                prior_3000_before="B", prior_3000_strict="none",
                lock_4701_before="none", lock_4701_strict="B",
                owner_by_boundary={k: [list(r) for r in v] for k, v in boundaries.items()},
                observed_requests=0)


if __name__ == "__main__":
    import sys
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    print(json.dumps(check(), sort_keys=True, allow_nan=False))
