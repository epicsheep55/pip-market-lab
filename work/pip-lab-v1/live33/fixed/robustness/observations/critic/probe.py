"""Synthetic Kraken fixtures. No client construction, startup or external requests."""
import json
import math
import sys
from contextlib import asynccontextmanager
from email.utils import formatdate
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx


HERE = Path(__file__).resolve().parents[1]
TRIAL = HERE.parents[1] / "operator" / "trial01"
NOW = 1_800_000_000
SYMBOLS = ("XBTUSD", "SOLUSD")


class Clock:
    def __init__(self):
        self.ns = 100_000_000_000

    def time(self):
        return NOW

    def monotonic(self):
        return self.ns / 1_000_000_000

    def monotonic_ns(self):
        return self.ns


def document(symbol, case):
    btc = symbol == SYMBOLS[0]
    end = NOW - (600 if case in ("limit", "aged_transfer", "stale")
                 else 300 if case in ("older", "prefix", "misplaced_latest") else 0)
    if case == "skew" and not btc:
        end -= 300
    if case == "off_grid":
        end -= 1
    bars = [[end - i*300, "100", "103", "98" if btc else "94", "100", "100", "9", 11]
            for i in range(288, -1, -1)]
    bars[-1][4] = "102" if btc else "95"
    if btc and case in ("prefix", "misplaced_latest"):
        initial = NOW if case == "misplaced_latest" else bars[0][0] - 300
        bars.insert(0, [initial, "100", "103", "98", "98", "100", "9", 11])
    if not btc:
        if case == "threshold":
            bars[-1][3] = bars[-1][4] = "90"
        if case == "low_high":
            bars[120][3] = "104"
        if case == "bad_price":
            bars[0][4] = "NaN"
        if case == "missing_close":
            bars[-1] = bars[-1][:4]
        if case == "short":
            bars.pop()
        if case == "gap":
            bars[31][0] += 300
        if case == "swapped":
            bars[30], bars[31] = bars[31], bars[30]
    key = "XXBTZUSD" if btc or case == "wrong_symbol" else "SOLUSD"
    doc = {"error": ["busy"] if case == "error" else [], "result": {key: bars, "last": end}}
    raw = json.dumps(doc, separators=(",", ":")).encode("ascii")
    if case == "malformed":
        return b"non-JSON"
    if case == "truncated":
        return raw[:-1]
    if case == "oversize":
        return raw.ljust(2097153, b" ")
    return raw


class Reply:
    def __init__(self, symbol, case, clock):
        self.clock, self.case = clock, case
        self.status_code = int(case[5:]) if case.startswith("http_") else 200
        raw = self.raw = document(symbol, case)
        date = formatdate(NOW + (1 if case == "future" else 0), usegmt=True)
        age = {"bad_age":"1.5", "negative":"-1", "stale":"601", "limit":"600",
               "aged_transfer":"600", "older":"5" if symbol == "XBTUSD" else "2"}.get(case, "0")
        headers = [("content-length", str(len(raw))), ("content-type", "application/json")]
        if case != "missing_date":
            headers.append(("date", date.replace("GMT", "+0000") if case == "bad_date" else date))
        if case != "missing_age":
            headers.append(("age", age))
        if case in ("dup_date", "dup_age"):
            headers.append(("date", date) if case == "dup_date" else ("age", age))
        if case in ("identity", "encoded"):
            headers.append(("content-encoding", "identity" if case == "identity" else "gzip"))
        self.headers = httpx.Headers(headers)

    async def aiter_bytes(self, chunk_size=65536):
        size = chunk_size or 65536
        if self.case == "read_error":
            raise httpx.ReadTimeout("synthetic")
        for start in range(0, len(self.raw), size):
            yield self.raw[start:start + size]
        if self.case == "aged_transfer":
            self.clock.ns += 1_000_000
        if self.case == "at_deadline":
            self.clock.ns += 5_000_000_000

    aiter_raw = aiter_bytes


class Inert:
    def __init__(self, clock, case):
        self.clock, self.case, self.calls = clock, case, []

    @asynccontextmanager
    async def stream(self, method, url, **options):
        parsed = httpx.URL(url, params=options["params"]) if "params" in options else httpx.URL(url)
        self.calls.append((method, str(parsed)))
        assert options["headers"]["Accept-Encoding"] == "identity"
        if self.case == "connect_error":
            raise httpx.ConnectTimeout("synthetic")
        symbol = parsed.params["pair"]
        if self.case == "delayed_second":
            reply = Reply(symbol, "limit", self.clock)
            if symbol == "SOLUSD":
                reply.headers["age"] = "0"
                reply.case = "aged_transfer"
            yield reply
        elif self.case.startswith("second_"):
            yield Reply(symbol, self.case[7:] if symbol == "SOLUSD" else "valid", self.clock)
        else:
            yield Reply(symbol, self.case, self.clock)


def baseline(feeds):
    # Preserve the two exact counterexamples for the staged calculation.
    with patch.object(feeds, "time", Clock()):
        output = []
        for symbol, token in zip(("BTC", "SOL"), SYMBOLS, strict=True):
            chart = []
            trend = feeds._trend(json.loads(document(token, "skew")), "Kraken", symbol, NOW, chart=chart)
            output.append((trend[2], chart[-1][0]))
        assert output == [(NOW, NOW), (NOW, NOW - 300)]
        sol = feeds._trend(json.loads(document("SOLUSD", "threshold")), "Kraken", "SOL", NOW)
        assert sol[0] > -10 and math.isclose(sol[0], -10)


@asynccontextmanager
async def timer(seconds):
    assert 0 < seconds <= 5
    yield


def drive(coro):
    try:
        coro.send(None)
    except StopIteration as finish:
        return finish.value
    finally:
        coro.close()
    raise AssertionError("unexpected suspension")


async def exercise(module, feeds):
    good = ("valid", "missing_age", "identity", "older", "limit", "threshold", "prefix")
    bad = ("missing_date", "future", "bad_date", "dup_date", "dup_age", "bad_age", "negative",
           "stale", "aged_transfer", "at_deadline", "off_grid", "skew", "short", "swapped",
           "gap", "wrong_symbol", "low_high", "bad_price", "missing_close", "error", "malformed",
           "truncated", "oversize", "encoded", "read_error", "connect_error", "http_403", "http_429",
           "http_503", "second_http_403", "second_http_429", "second_read_error",
           "second_missing_date", "second_truncated", "delayed_second", "misplaced_latest")
    expected_calls = [("GET", f"https://api.kraken.com/0/public/OHLC?pair={s}&interval=5") for s in SYMBOLS]
    failures = {}
    dispatch = 0
    for case in good + bad:
        clock = Clock()
        client = Inert(clock, case)
        try:
            with patch.object(module, "time", clock), patch.object(feeds, "time", clock):
                result = await module._macros(client, clock.monotonic() + 5)
            assert 0 < len(client.calls) <= 2 and client.calls == expected_calls[:len(client.calls)], "unexpected route"
            if case.startswith("second_") or case == "delayed_second":
                assert len(client.calls) == 2, "missing second leg"
            if case in bad:
                assert result == {}, "accepted invalid input"
                continue
            assert len(client.calls) == 2 and set(result) == {"btc_change_pct", "sol_change_pct",
                "macro_at", "volatility_pct"}, "valid pair missing"
            assert math.isclose(result["btc_change_pct"], 2)
            if case == "threshold":
                assert result["sol_change_pct"] <= -10 and math.isclose(result["sol_change_pct"], -10), "rounded across veto"
                assert math.isclose(result["volatility_pct"], 13)
            else:
                assert math.isclose(result["sol_change_pct"], -5)
                assert math.isclose(result["volatility_pct"], 9)
            assert result["macro_at"] == NOW - {"limit":600, "older":5}.get(case, 0), "wrong oldest clock"
        except Exception as exc:
            failures[case] = str(exc) if isinstance(exc, AssertionError) else type(exc).__name__
        finally:
            dispatch += len(client.calls)
    if failures:
        raise AssertionError(failures)
    return dict(valid=len(good), rejected=len(bad), requests=dispatch)


def run():
    previous = sys.path[:]
    try:
        sys.path[:0] = [str(TRIAL), str(HERE)]
        import public_observations
        from data import feeds
        assert Path(public_observations.__file__).resolve() == HERE / "public_observations.py"
        assert Path(feeds.__file__).resolve() == TRIAL / "data/feeds.py"
        baseline(feeds)
        with patch.object(public_observations, "asyncio", SimpleNamespace(timeout=timer)):
            return drive(exercise(public_observations, feeds))
    finally:
        sys.path[:] = previous


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
