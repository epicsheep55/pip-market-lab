"""Exercise guard latency, expiry and failures through the isolated clock harness."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[1]
FAILED = "e55a619d1c872f15806af027ac25d954448391ba9b71fcf61202cf336ffee48c"
V2 = "1f863ef3106bda25c98807640c0ca9fa7df7d2398fcd2ae92cbd682fda643e32"
# Retain only the first draft's line edits to the manifest-pinned trial.
FIRST_EDITS = [(246,
  246,
  'def _reference_check(reference_guard, c, usdc, deadline):\n'
  '    """A reference attempt may neither change endpoints nor outlive its inputs."""\n'
  '    if time.monotonic() >= deadline:\n'
  '        raise TimeoutError\n'
  '    try:\n'
  '        valid = reference_guard(c, usdc)\n'
  '    except Exception:\n'
  '        raise Unavailable("expired market evidence") from None\n'
  '    if valid is not True:\n'
  '        raise Unavailable("expired market evidence")\n'
  '    # Synchronous work can cross a deadline before asyncio delivers cancellation.\n'
  '    if time.monotonic() >= deadline:\n'
  '        raise TimeoutError\n'
  '\n'
  '\n'),
 (249, 250, '               usdc: float | None = None, reference_guard=None):\n'),
 (267,
  269,
  '        params = route_preview.params(preview_point, src, dst, raw)\n'
  '        if reference_guard is not None:\n'
  '            _reference_check(reference_guard, c, usdc, deadline)\n'
  '        data = await _request(client, "GET", endpoint, ttl=8, auth=None, params=params)\n'),
 (273,
  273,
  '        if reference_guard is not None:\n'
  '            _reference_check(reference_guard, c, usdc, deadline)\n'),
 (373,
  374,
  '                        preview=False, usdc: float | None = None, reference_guard=None) -> '
  'Candidate:\n'),
 (394,
  394,
  '    if reference_guard is not None and (preview is not True or narrow_bridge):\n'
  '        return replace(empty, quote_status="invalid reference preview")\n'
  '    guard_args = {} if reference_guard is None else {"reference_guard": reference_guard}\n'),
 (400,
  400,
  '            if reference_guard is not None:\n'
  '                _reference_check(reference_guard, c, usdc, deadline)\n'),
 (407,
  408,
  '                                           preview_point=point, usdc=usdc, **guard_args)\n'),
 (417,
  418,
  '                                                       preview_point=point, usdc=usdc, '
  '**guard_args)\n'),
 (423,
  423,
  '            if reference_guard is not None:\n'
  '                _reference_check(reference_guard, c, usdc, deadline)\n')]


def first(h):
    lines = h["source_text"]().splitlines(keepends=True)
    for start, end, text in reversed(FIRST_EDITS):
        lines[start:end] = [text]
    original = "".join(lines)
    assert sha256(original.encode()).hexdigest() == FAILED
    return original


def probe(h, source, stage, lag=0, *, name="one", service=100, result=True,
          eligible_until=None, guard_until=None, read_last=False):
    dispatch = []
    target_sent = []
    rows = {}
    calls = []
    def fixture(symbol, loop):
        def guard(c, rate):
            assert symbol == c.mint and rate == 1.0
            if symbol != name:
                return True
            now = round(loop.time() * 1000)
            calls.append(now)
            if len(calls) == stage:
                loop.elapsed = round(loop.elapsed + lag / 1000, 9)
                if isinstance(result, Exception):
                    raise result
                if result is not True:
                    return result
            if read_last:
                now = round(loop.time() * 1000)
            return guard_until is None or now <= guard_until
        return {"reference_guard": guard}

    test = h["run_case"]
    scope = test.__globals__
    original = scope["source_calls"]
    def capture(text, env):
        transport = env["_request"]
        clock = env["time"].monotonic
        async def wrapped(*args, **kwargs):
            assert kwargs["ttl"] == 8
            dispatch.append(round(clock()*1000))
            if name in kwargs["params"][1:3]:
                target_sent.append(dispatch[-1])
            return await transport(*args, **kwargs)
        env["_request"] = wrapped
        if eligible_until is not None:
            env["route_preview"].eligible = lambda c, t: c.mint != name or round((t-1000)*1000) <= eligible_until
        original(text, env)
        evaluate = env["enrich_quotes"]
        async def record(*args, **kwargs):
            row = await evaluate(*args, **kwargs)
            rows[row.mint] = (row, round(clock()*1000))
            return row
        env["enrich_quotes"] = record
        return env

    scope["source_calls"] = capture
    try:
        try:
            test(source, service, fixture=fixture)
        except AssertionError as ex:
            # Preserve the harness's known failed assertion. Do not mask an
            # earlier callback, cleanup, TTL, timer or credential assertion.
            tb = ex.__traceback__
            while tb.tb_next:
                tb = tb.tb_next
            if (tb.tb_frame.f_code is not test.__code__ or len(rows) != 3
                    or not any(b-a < 2100 for a,b in zip(dispatch, dispatch[1:]))):
                raise
            assert [v[2] for v in tb.tb_frame.f_locals["dispatch"]] == dispatch
    finally:
        scope["source_calls"] = original
    for row, _ in rows.values():
        if row.quote_full:
            assert row.quote_status == "verified"
            assert (row.entry_quote_raw, row.tokens_quote_raw, row.return_quote_raw) == (500000, 456789, 499999)
            assert row.quote_pool == row.pair and row.quote_mint_in_scope == row.mint
        else:
            assert not (row.quote_pool or row.quote_mint_in_scope)
            assert all(getattr(row, key) is None for key in ("quote_at", "exit_quote_at",
                "entry_quote_raw", "tokens_quote_raw", "return_quote_raw", "impact_pct", "quote_usdc_price"))
    target, when = rows[name]
    return dict(status=target.quote_status, complete=target.quote_full, ms=when,
                dispatch=dispatch, target_sent=target_sent, calls=calls)


def check(h, source):
    deadline = [probe(h, source, 6, lag, name="three", service=3320)
                for lag in (79, 80, 81)]
    assert [v["ms"] for v in deadline] == [19999, 20000, 20001]
    assert [v["complete"] for v in deadline] == [True, False, False]
    pair = [probe(h, source, 6, lag) for lag in (9799, 9800, 9801)]
    assert [v["ms"] for v in pair] == [11999, 12000, 12001]
    pacing = probe(h, source, 2, 100)["dispatch"]
    expiry = probe(h, source, 6, 1, eligible_until=2200, guard_until=2200)
    assert expiry["ms"] == 2201
    blocked = 0
    for stage in range(1, 7):
        for error in (False, None, 1, ValueError(), RuntimeError(), TimeoutError()):
            row = probe(h, source, stage, result=error)
            assert not row["complete"] and len(row["calls"]) == stage
            assert row["status"].endswith("expired market evidence")
            assert len(row["dispatch"]) == (4 if stage <= 2 else 5 if stage <= 4 else 6)
            blocked += 1
    return dict(deadline_ok=[v["complete"] for v in deadline], pair_ok=[v["complete"] for v in pair],
                after_expiry=expiry["complete"], gap_ms=pacing[1]-pacing[0], guard_failures=blocked)


def additional(h, source):
    # Delayed exit check while under the batch limit, then the batch limit
    # while under pair age. Exact equality is allowed for pair age only.
    ages = [probe(h, source, 4, lag) for lag in (9899, 9900, 9901)]
    batch = [probe(h, source, 4, lag, name="three", service=3980)
             for lag in (99, 100, 101)]
    assert all(not r["complete"] for r in ages + batch)
    exits = [[r["target_sent"][1:] for r in group] for group in (ages, batch)]
    assert exits == [[[11999], [12000], []], [[19999], [], []]]
    # The mark in this probe is visible only to the reference callback.
    # Migration remains eligible. No further HTTP payloads are introduced.
    mark = {}
    for read_last in (False, True):
        entry, exit_, final = (probe(h, source, stage, 1, guard_until=bound, read_last=read_last)
                               for stage, bound in ((2, 0), (4, 2100), (6, 2200)))
        assert not entry["complete"] and not exit_["complete"]
        assert final["ms"] == 2201
        mark["last" if read_last else "first"] = [
            entry["target_sent"], exit_["target_sent"], final["complete"]]
    assert mark == {"first": [[1], [0, 2101], True], "last": [[], [0], False]}
    return {"exit_dispatch": exits, "mark": mark}


def run():
    h = run_path(str(ROOT / "clock_model.py"))
    failed = first(h)
    before = check(h, failed)
    assert before["pair_ok"] == [True, True, True] and before["gap_ms"] == 2000
    assert before["after_expiry"]
    v2 = (ROOT / "v2/data/entry_quotes.py").read_bytes()
    assert sha256(v2).hexdigest() == V2
    proposal = v2.decode("utf-8-sig")
    after = check(h, proposal)
    assert after["pair_ok"] == [True, True, False] and after["gap_ms"] == 2100
    assert not after["after_expiry"]
    return {"first": before, "v2": after, **additional(h, proposal)}
