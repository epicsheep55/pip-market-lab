"""Prepare a single unapplied, reference-only timing change in memory."""
from clock_model import source_text
from difflib import unified_diff

def staged():
    data=source_text()
    def apply(before,after):
        nonlocal data
        assert data.count(before)==1,before
        data=data.replace(before,after)

    target="async def _leg(client, pace: _Pace, c: Candidate, src: str, dst: str, raw: int,"
    apply(target,'''def _reference_check(reference_guard, c, usdc, deadline):
    """A reference attempt may neither change endpoints nor outlive its inputs."""
    if time.monotonic() >= deadline:
        raise TimeoutError
    try:
        valid = reference_guard(c, usdc)
    except Exception:
        raise Unavailable("expired market evidence") from None
    if valid is not True:
        raise Unavailable("expired market evidence")
    # Synchronous work can cross a deadline before asyncio delivers cancellation.
    if time.monotonic() >= deadline:
        raise TimeoutError


'''+target)
    apply("               usdc: float | None = None):\n    if time.monotonic()",
          "               usdc: float | None = None, reference_guard=None):\n    if time.monotonic()")
    apply("                        preview=False, usdc: float | None = None) -> Candidate:",
          "                        preview=False, usdc: float | None = None, reference_guard=None) -> Candidate:")
    target='    leg = "entry"\n    try:\n        pace ='
    apply(target,'''    if reference_guard is not None and (preview is not True or narrow_bridge):
        return replace(empty, quote_status="invalid reference preview")
    guard_args = {} if reference_guard is None else {"reference_guard": reference_guard}
'''+target)
    target="        async with asyncio.timeout(_BATCH_SECONDS), pace.lock:"
    apply(target,target+'''
            if reference_guard is not None:
                _reference_check(reference_guard, c, usdc, deadline)''')
    target="        data = await _request(client, \"GET\", endpoint, ttl=8, auth=None,\n                              params=route_preview.params(preview_point, src, dst, raw))"
    apply(target,'''        params = route_preview.params(preview_point, src, dst, raw)
        if reference_guard is not None:
            _reference_check(reference_guard, c, usdc, deadline)
        data = await _request(client, "GET", endpoint, ttl=8, auth=None, params=params)''')
    target="        return at, minimum, impact"
    apply(target,'''        if reference_guard is not None:
            _reference_check(reference_guard, c, usdc, deadline)
'''+target)
    target="preview_point=point, usdc=usdc)"
    assert data.count(target)==2
    data=data.replace(target,"preview_point=point, usdc=usdc, **guard_args)")
    target="        return replace(empty, quote_at=at, exit_quote_at=back_at, entry_quote_raw=int(units),"
    apply(target,'''            if reference_guard is not None:
                _reference_check(reference_guard, c, usdc, deadline)
'''+target)
    return data

def diff():
    return "".join(unified_diff(source_text().splitlines(True),staged().splitlines(True),
                                fromfile="a/data/entry_quotes.py",tofile="b/data/entry_quotes.py"))
