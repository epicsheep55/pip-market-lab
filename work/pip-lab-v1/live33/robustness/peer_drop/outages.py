"""Read-only synthetic BTC/SOL provider cases. No application imports or client."""
import ast
import asyncio
from collections import Counter
from email.utils import formatdate, parsedate_to_datetime
from hashlib import sha256
import json
import math
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit


SOURCE = Path(__file__).resolve().parents[1] / "baseline/feeds.py"


def _source_text():
    raw = SOURCE.read_bytes()
    if sha256(raw).hexdigest() != "46861352a027baf4e3cc9ce306a3cdf8c3bccf65545288e64b8b97a51e8a1596":
        raise ValueError("PIP-463 baseline source fingerprint mismatch")
    return raw.decode("utf-8-sig")


def _extract(clock):
    tree = ast.parse(_source_text())
    names = {"_num", "_count", "_map", "_binance_rows", "_chart", "_trend"}
    methods = {"_fetch", "_macro", "_binance", "_macros"}
    functions = [x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name in names]
    owner = next(x for x in tree.body if isinstance(x, ast.ClassDef) and x.name == "MarketFeeds")
    functions.extend(x for x in owner.body if isinstance(x, ast.AsyncFunctionDef) and x.name in methods)
    assert {x.name for x in functions} == names | methods
    assert not any(isinstance(x, (ast.Import, ast.ImportFrom)) for fn in functions for x in ast.walk(fn))
    # The response stream, host parser and both clocks are substitutes. No real HTTP library.
    env = dict(time=clock, json=json, math=math, asyncio=asyncio, MAX_AGE=60,
               parsedate_to_datetime=parsedate_to_datetime, _report_mint=lambda url: "",
               httpx=SimpleNamespace(URL=lambda url: SimpleNamespace(host=urlsplit(url).hostname),
                                     HTTPError=OSError))
    for stmt in tree.body:
        if not isinstance(stmt, ast.Assign):
            continue
        if isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id in (
                "BINANCE", "USDC_USD", "_DEFAULT_RESPONSE_BYTES"):
            env[stmt.targets[0].id] = ast.literal_eval(stmt.value)
        if isinstance(stmt.targets[0], ast.Tuple) and [x.id for x in stmt.targets[0].elts] == ["PEG_MIN", "PEG_MAX"]:
            env["PEG_MIN"], env["PEG_MAX"] = ast.literal_eval(stmt.value)
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(SOURCE), "exec"), env)
    return type("SyntheticFeeds", (), {name: env[name] for name in methods})


class Clock:
    tick = 0

    def time(self):
        return 1_800_000_000 + self.tick

    def monotonic(self):
        return 100 + self.tick


class Reply:
    def __init__(self, now, payload=None, status=200):
        self.status_code = status
        self.headers = {"date": formatdate(now, usegmt=True)}
        self.content = json.dumps(payload).encode("ascii")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def aiter_bytes(self, size):
        yield self.content


def _labels(url):
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    if parts.hostname == "api.kraken.com":
        return "Kraken." + ("BTC" if query["pair"][0] == "XBTUSD" else "SOL")
    if parts.hostname == "api.exchange.coinbase.com":
        return "Coinbase." + parts.path.split("/")[2][:3]
    if parts.hostname == "data-api.binance.vision":
        return "Binance." + query["symbol"][0]
    if parts.hostname == "api.coingecko.com":
        return "USDC.USD"
    raise AssertionError("Unexpected provider")


class Fixture:
    def __init__(self, clock):
        self.clock = clock
        self.attempts = []
        self.limited = False
        self.peg_age = 0
        self.peg_price = 1

    def stream(self, method, url, **options):
        assert method == "GET" and not options
        label = _labels(url)
        self.attempts.append(label)
        now = self.clock.time()
        if self.limited and label in ("Kraken.SOL", "Coinbase.SOL"):
            return Reply(now, status=429)
        times = range((now // 300 - 288)*300, now + 1, 300)
        if label.startswith("Kraken"):
            name = "XXBTZUSD" if label.endswith("BTC") else "SOLUSD"
            rows = [[t, 100, 101, 99, 100, 100, 10, 4] for t in times]
            return Reply(now, {"error": [], "result": {name: rows}})
        if label == "USDC.USD":
            return Reply(now, {"usd-coin": {"usd": self.peg_price, "last_updated_at": now - self.peg_age}})
        if label.startswith("Binance"):
            value = 1 if label.endswith("USDCUSDT") else 100
            rows = [[t * 1000, value, value, value, value, 5, t * 1000 + 299999, 5, 1, 5, 5, 0] for t in times]
            return Reply(now, rows)
        raise AssertionError("Unexpected fixture route")


async def _exercise():
    clock = Clock()
    feeds = _extract(clock)

    def fresh():
        obj = feeds()
        obj.client, obj.cooldown = Fixture(clock), {}
        return obj

    async def scan(obj):
        obj.client.attempts.clear()
        calls, suppressed = [], []

        async def observed(url, max_age):
            calls.append(_labels(url))
            result = await feeds._fetch(obj, url, max_age)
            if result[2] == "cooldown":
                suppressed.append(_labels(url))
            return result

        obj._fetch = observed
        observations = await obj._macros()
        assert Counter(calls) == Counter(obj.client.attempts) + Counter(suppressed)
        sources = {symbol: source for symbol, (_, source, _) in zip(("BTC", "SOL"), observations)}
        return dict(status=sources, both_present=all(trend is not None for trend, _, _ in observations),
                    requested=len(calls), attempted=len(obj.client.attempts), suppressed=len(suppressed),
                    attempted_labels=sorted(obj.client.attempts), suppressed_labels=sorted(suppressed))

    out = {"primary": await scan(fresh())}
    for key, age, price in (("valid_peg", 120, 1), ("off_peg", 0, .994), ("stale_peg", 121, 1)):
        fixture = fresh()
        fixture.client.limited, fixture.client.peg_age, fixture.client.peg_price = True, age, price
        out[key] = await scan(fixture)
    # The last fixture retains its host-wide 429 deadlines. Upstreams are healthy again.
    fixture.client.limited = False
    clock.tick = 59
    out["cooldown_59"] = await scan(fixture)
    clock.tick = 60
    out["recovered_60"] = await scan(fixture)
    assert out["primary"]["status"] == out["recovered_60"]["status"] == {"BTC": "Kraken", "SOL": "Kraken"}
    assert out["valid_peg"]["status"] == {"BTC": "Kraken", "SOL": "Binance USDC"}
    assert out["valid_peg"]["both_present"]
    for key in ("off_peg", "stale_peg"):
        assert not out[key]["both_present"] and out[key]["status"]["BTC"] == "Kraken"
        assert out[key]["status"]["SOL"] == "Kraken HTTP 429 / Coinbase HTTP 429 / USDC/USD unverified"
    assert out["cooldown_59"]["suppressed_labels"] == ["Coinbase.BTC", "Coinbase.SOL", "Kraken.BTC", "Kraken.SOL"]
    assert all("USDC/USD unverified" in text for text in out["cooldown_59"]["status"].values())
    assert [(r["attempted"], r["suppressed"]) for r in out.values()] == [(2, 0), (6, 0), (6, 0), (6, 0), (4, 4), (2, 0)]
    return out


def run():
    return asyncio.run(_exercise())


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
