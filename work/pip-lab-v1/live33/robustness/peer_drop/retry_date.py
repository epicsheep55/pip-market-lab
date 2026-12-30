"""Exercise a one-expression backoff proposal on isolated scanner functions."""
import ast
import asyncio
from email.utils import format_datetime, formatdate, parsedate_to_datetime
import json
import math
from pathlib import Path
from runpy import run_path


def retry_wait(value, status, now):
    """Only the existing non-Gecko 418/429 branch. Never shrink its default for dates."""
    if status not in (418, 429):
        raise ValueError("Outside the temporary cooldown branch")
    default = 86400 if status == 418 else 60
    if type(value) not in (int, float, str):
        return default
    try:
        seconds = float(value)
    except (ValueError, OverflowError):
        pass
    else:
        # Preserve the scanner's existing _num(value, 1) acceptance range.
        return seconds if math.isfinite(seconds) and 1 <= seconds <= 1e16 else default
    if not isinstance(value, str) or len(value) != 29:
        return default
    try:
        date = parsedate_to_datetime(value)
        if (date.tzinfo is None or date.utcoffset().total_seconds() != 0
                or format_datetime(date, usegmt=True) != value):
            return default
        seconds = date.timestamp() - now
    except (ValueError, TypeError, OverflowError, OSError):
        return default
    return max(default, seconds) if math.isfinite(seconds) else default


def _isolated(source, clock, proposed):
    cls = source["_extract"](clock)
    if not proposed:
        return cls
    # Change a parsed copy in memory. The real installed file is read only.
    tree = ast.parse(source["_source_text"]())
    feeds = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == "MarketFeeds")
    fn = next(x for x in feeds.body if isinstance(x, ast.AsyncFunctionDef) and x.name == "_fetch")
    changes = [x for x in ast.walk(fn) if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name)
               and x.targets[0].id == "wait"]
    assert len(changes) == 1 and "retry-after" in ast.unparse(changes[0].value)
    changes[0].value = ast.parse(
        "retry_wait(response.headers.get('retry-after'), response.status_code, time.time())",
        mode="eval").body
    env = dict(cls._fetch.__globals__, retry_wait=retry_wait)
    exec(compile(ast.Module(body=[fn], type_ignores=[]), "<offline-cooldown>", "exec"), env)
    cls._fetch = env["_fetch"]
    return cls


async def _exercise():
    source = run_path(str(Path(__file__).with_name("outages.py")))
    clock = source["Clock"]()
    future = formatdate(clock.time() + 180, usegmt=True)
    normal_url = "https://api.kraken.com/synthetic"
    blocked_url = "https://data-api.binance.vision/synthetic"

    class Response(source["Reply"]):
        def __init__(self, code, header, pause=None, release=None):
            super().__init__(clock.time(), {}, code)
            if header is not None:
                self.headers["retry-after"] = header
            self.pause, self.release = pause, release

        async def __aenter__(self):
            if self.pause is not None:
                await self.pause.wait()
            return self

        async def __aexit__(self, *args):
            if self.release is not None:
                self.release.set()

    class Transport:
        def __init__(self, replies):
            self.replies = replies
            self.calls = 0

        def stream(self, method, url, **kw):
            assert method == "GET" and url in (normal_url, blocked_url) and not kw
            self.calls += 1
            return self.replies.pop(0) if self.replies else Response(200, None)

    async def check(cls, code, header):
        clock.tick = 0
        fixture = cls()
        fixture.client, fixture.cooldown = Transport([Response(code, header)]), {}
        initial = await fixture._fetch(normal_url, 600)
        assert initial[2] == "HTTP " + str(code) and fixture.client.calls == 1
        delay = fixture.cooldown["api.kraken.com"] - clock.monotonic()
        observed = {}
        for step in (59, 60, 179, 180):
            clock.tick = step
            observed[str(step)] = (await fixture._fetch(normal_url, 600))[2]
        return {"seconds": delay, "checks": observed, "attempted": fixture.client.calls}

    async def overlap(cls, later_code):
        clock.tick = 0
        obj, barrier = cls(), asyncio.Event()
        # Both requests have entered before the longer cooldown or permanent block arrives.
        obj.client = Transport([Response(429, "5", pause=barrier), Response(later_code, "180", release=barrier)])
        obj.cooldown = {}
        statuses = await asyncio.gather(obj._fetch(blocked_url, 120), obj._fetch(blocked_url, 120))
        assert [r[2] for r in statuses] == ["HTTP 429", f"HTTP {later_code}"]
        deadline = obj.cooldown["data-api.binance.vision"]
        assert deadline == (clock.monotonic() + 180 if later_code == 429 else float("inf"))
        clock.tick = 179 if later_code == 429 else 1_000_000
        assert (await obj._fetch(blocked_url, 120))[2] == "cooldown" and obj.client.calls == 2
        return "180 seconds" if later_code == 429 else "blocked"

    out = {}
    for proposed in (False, True):
        cls = _isolated(source, clock, proposed)
        numeric = await check(cls, 429, "180")
        dated = await check(cls, 429, future)
        assert numeric["seconds"] == 180 and numeric["checks"]["179"] == "cooldown"
        assert numeric["checks"]["180"] == "OK" and numeric["attempted"] == 2
        assert dated["seconds"] == (180 if proposed else 60)
        if proposed:
            assert dated == numeric
        else:
            assert dated["checks"]["60"] == "OK" and dated["attempted"] == 4
        defaults = {}
        for code in (429, 418):
            fallback = 86400 if code == 418 else 60
            for header in (None, "garbage", "NaN", "0", "Thu, 99 Xxx 2026 00:00:00 GMT",
                           formatdate(1_799_999_999, usegmt=True), formatdate(1_800_000_030, usegmt=True)):
                assert (await check(cls, code, header))["seconds"] == fallback
            defaults[str(code)] = fallback
        assert (await check(cls, 418, future))["seconds"] == 86400
        assert (await check(cls, 418, "180"))["seconds"] == 180
        overlaps = {str(code): await overlap(cls, code) for code in (429, 403, 451)}
        out["proposed" if proposed else "installed"] = dict(numeric=numeric, date=dated,
            preserved_defaults=defaults, overlapping_responses=overlaps)
    return out


def run():
    return asyncio.run(_exercise())


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
