"""PIP-389. Read static code. Model only /order starts on one shared client."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import sys

_ROOT = Path(__file__).resolve().parents[3] / "steps/screen"
_PINS = {
    "data/entry_quotes.py": (
        "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
        "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496"),
    "data/market_checks.py": (
        "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107",
        "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b"),
    "core/pipeline.py": ("0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",) * 2,
}


def _source(version, name):
    path = _ROOT / version / name
    if path.resolve(strict=True) != path:
        raise ValueError("redirected source")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != _PINS[name][int(version == "strict")]:
        raise ValueError("unreviewed source")
    return ast.parse(raw)


def _fn(tree, name):
    f, = [n for n in ast.walk(tree) if type(n) is ast.AsyncFunctionDef and n.name == name]
    return ast.unparse(f)


def _verify(version):
    quotes, checks, pipeline = [_source(version, name) for name in _PINS]
    const = {n.targets[0].id: ast.literal_eval(n.value) for n in quotes.body
             if type(n) is ast.Assign and type(n.targets[0]) is ast.Name
             and n.targets[0].id in ("_GAP", "_BATCH_SECONDS", "_LEG_SECONDS")}
    assert const == {"_GAP": 2.1, "_BATCH_SECONDS": 20, "_LEG_SECONDS": 4.5}
    live = _fn(pipeline, "live_cycle")
    assert "limit: int=3" in live
    screen, = [n for n in ast.walk(pipeline) if type(n) is ast.Call and ast.unparse(n.func) == "screen"]
    assert ast.literal_eval(screen.args[4]) is True
    assert "not plan_quotes" in _fn(checks, "screen")
    assert "await asyncio.gather(*(self._routes(client, tokens[i]" in ast.unparse(pipeline)
    assert "return await enrich_quotes(client, token, plan)" in _fn(pipeline, "_routes")
    leads, leg, batch = [_fn(quotes, name) for name in ("public_leads", "_leg", "enrich_quotes")]
    assert all("_PACING.setdefault(client, _Pace())" in body for body in (leads, batch))
    assert "pace.lock.locked()" in leads and "pace.due = time.monotonic() + _GAP" in leads
    assert "60 if status == 'HTTP 429' else 600" in leads
    assert "async with asyncio.timeout(_BATCH_SECONDS), pace.lock:" in batch
    assert batch.count("await _leg(") == 2 and "at + 12" in batch
    assert "if impact > MAX_SLIPPAGE_PCT:" in batch and "exit quote skipped" in batch
    assert "return replace(empty, quote_status=" in batch and "quote timed out" in batch
    assert leg.count("await _request(client, 'GET', QUOTE,") == 1
    assert "time.monotonic() < _COOL.get(client, {}).get('api.jup.ag', 0)" in leg
    assert "wait = pace.due - time.monotonic()" in leg and "await asyncio.sleep(wait)" in leg
    assert "pace.due = time.monotonic() + _GAP" in leg
    assert "except _BridgeMismatch as exc:" in leg and leg.count("return await _leg(") == 1
    assert "alternate or now < pace.next_alternate" in leg
    assert "pace.next_alternate = now + _BATCH_SECONDS" in leg
    assert "start + (2 if entry is None else 1) * _LEG_SECONDS > deadline" in leg
    assert "latest_age = 12 - (start - now) - _LEG_SECONDS" in leg
    assert "Decimal(minimum) <" in leg and "Decimal('.95')" in leg
    if version == "strict":
        assert leg.index("_screen_metadata(data, src, dst, raw, out, {})") < leg.index("pace.next_alternate =")
    request = _fn(checks, "_request")
    assert "state = _COOL.setdefault(client, {})" in request
    assert "asyncio.timeout(4.5)" in request and "timeout=4, follow_redirects=False" in request
    assert request.count("client.stream(") == 1
    assert "if r.status_code == 429:" in request and "delay = 60" in request
    assert "min(86400, max(10, delay))" in request
    assert "if r.status_code in (401, 403, 451):" in request and "time.monotonic() + 600" in request
    assert "raise Unavailable('rate limited')" in request
    return tuple(int(const[name] * 1000) for name in ("_GAP", "_BATCH_SECONDS", "_LEG_SECONDS"))


def _schedule(limits, due=0, reserved=0, latency=0, mismatch=None, status=None, cool=0):
    """Serial lock, all three candidates ready at t=0. Milliseconds. No external traffic."""
    gap, deadline, leg = limits
    now = pairs = retries = 0
    starts = []
    for rank in range(3):
        if now >= deadline or now < cool:
            break
        first = None
        for side in ("buy", "sale"):
            start = max(now, due)
            if start >= deadline:
                return starts, pairs, retries
            starts.append(start)
            if side == "buy":
                first = start
            due = start + gap
            now = start + min(latency, leg)
            if now >= deadline or latency >= leg:
                break
            if status is not None and len(starts) == 1:
                cool = now + {429: 10000, 401: 600000, 403: 600000, 451: 600000}.get(status, 0)
                break
            if mismatch == (rank, side):
                start = max(now, due)
                if now < reserved or start + (2 if side == "buy" else 1) * leg > deadline:
                    break
                if side == "sale" and start - first + leg > 12000:
                    break
                reserved = now + deadline
                starts.append(start)
                retries += 1
                if side == "buy":
                    first = start
                now, due = start + latency, start + gap
                if now >= deadline:
                    break
            if side == "sale" and now - first <= 12000:
                pairs += 1
    return starts, pairs, retries


def check():
    if not __debug__ or sys.version_info[:2] != (3, 12):
        raise ValueError("requires Python 3.12 with assertions")
    params = _verify("strict")
    assert _verify("before") == params
    gap, batch, leg = params
    results = {}
    for name, due in (("cold", 0), ("previous_start_just_now", gap)):
        base = _schedule(params, due)
        assert base == ([due + i * gap for i in range(6)], 3, 0)
        with_retry = _schedule(params, due, mismatch=(0, "buy"))
        assert with_retry == ([due + i * gap for i in range(7)], 3, 1)
        blocked = _schedule(params, due, reserved=batch, mismatch=(0, "buy"))
        assert (len(blocked[0]), *blocked[1:]) == (5, 2, 0)
        late_buy = _schedule(params, due, mismatch=(2, "buy"))
        late_sale = _schedule(params, due, mismatch=(2, "sale"))
        assert late_buy[1:] == ((2, 0) if due else (3, 1))
        assert late_sale[1:] == (3, 1)
        slow = _schedule(params, due, latency=4490)
        assert (len(slow[0]), slow[1]) == ((4, 1) if due else (5, 2))
        assert _schedule(params, due, latency=4500)[1:] == (0, 0)
        results[name] = dict(sixth_start_ms=base[0][-1], seventh_start_ms=with_retry[0][-1],
                             third_buy_retry_fits=bool(late_buy[2]), third_sale_retry_fits=bool(late_sale[2]),
                             slow_4490ms_starts=len(slow[0]), slow_4490ms_pairs=slow[1])
    assert _schedule(params, cool=1000) == ([], 0, 0)
    for status in (429, 401, 403, 451):
        assert _schedule(params, status=status) == ([0], 0, 0)
    for status in (400, 418, 500):
        assert _schedule(params, status=status)[1:] == (2, 0)
    return dict(candidates=3, endpoint="/order", shared_client=True, max_completed_pairs=3,
                starts_without_retry_max=6, starts_with_retry_max=7, extra_attempts_max=1,
                retry_unavailable_throughout_max_starts=6, minimum_starts=0,
                gap_ms=gap, simultaneous_deadline_ms=batch, leg_timeout_ms=leg,
                latest_buy_retry_start_ms=batch - 2 * leg, latest_sale_retry_start_ms=batch - leg,
                sale_retry_max_age_at_start_ms=12000 - leg, ideal=results,
                held_first_response_starts=1, active_cooldown_starts=0,
                order_429_seconds=dict(minimum=10, fallback=60, maximum=86400),
                order_600s_statuses=[401, 403, 451], leads_600s_statuses=[401, 403, 418, 451],
                leads_429_seconds=60, independent_preview_counted=False,
                scope="Three simultaneous eligible /order candidates, one client, no external traffic. "
                      "Ideal timing assumes instant replies. Slow examples assume all legs take 4490 ms. "
                      "HTTP errors do not receive a route retry. Counts are starts, not observations.")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
