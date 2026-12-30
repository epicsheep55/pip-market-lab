"""Offline clock regression check. No application imports or network-capable client."""
import ast
import asyncio
from decimal import Decimal
from email.utils import parsedate_to_datetime
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
import time
import unittest
from weakref import WeakKeyDictionary

HERE = Path(__file__).resolve().parent
OP = HERE.parent / "operator"
SOURCE = "data/market_checks.py"
AGE = "tests/test_response_age.py"
FIX = {
    SOURCE: "776495955165b571232ebebf9cc0ee37fda6de89f77cbb145154b315ac893635",
    AGE: "ab98582dde9bfda2c30648891d4e408f61aa9ae0e266251e12dffadacdcc68b2",
}


def read(version, path):
    expected = json.loads((OP/(version + ".json")).read_bytes())[path]
    if path in FIX and version == "trial02":
        assert expected == FIX[path]
    raw = (OP/version/path).read_bytes()
    assert sha256(raw).hexdigest() == expected
    return raw.decode("utf-8").replace("\r\n", "\n")


def check():
    installed = json.loads((OP/"Baseline.json").read_bytes())
    for name in ["tests/test_connected_paths.py", "tests/test_direct_window.py"]:
        assert read("trial02", name) == read("trial01", name)
        assert installed[name] == sha256((OP/"trial02"/name).read_bytes()).hexdigest()
    after = read("trial02", SOURCE)
    before = read("trial01", SOURCE)
    assert after.replace("from time import monotonic_ns as _response_clock\n", "").replace(
        "_response_clock()", "time.monotonic_ns()") == before
    age = read("trial01", AGE)
    assert age.count('patch.object(market, "time", clock)') == 1
    revised = read("trial02", AGE)
    assert revised.count('patch.object(market, "_response_clock", clock.monotonic_ns)') == 1
    for tag, source, suite in [("trial01", before, age), ("trial02", after, revised)]:
        # Execute only the three scoped symbols. The URL parser accepts a synthetic
        # host, and the only client available is the test's MemoryClient.
        symbols = {"Unavailable", "_unique", "_request"}
        tree = ast.parse(source)
        tree.body = [n for n in tree.body if getattr(n, "name", None) in symbols]
        assert len(tree.body) == 3
        mock = SimpleNamespace(URL=lambda _: SimpleNamespace(
            scheme="https", host="memory.invalid", userinfo="", fragment=""),
            HTTPError=RuntimeError, InvalidURL=ValueError)
        context = dict(asyncio=asyncio, json=json, Decimal=Decimal, _LIMIT=196608,
            _COOL=WeakKeyDictionary(), parsedate_to_datetime=parsedate_to_datetime,
            QUOTE="order", PRICE="price", SOLANA="rpc", httpx=mock, time=time)
        if tag != "trial01":
            context["_response_clock"] = time.monotonic_ns
        import types
        market = types.ModuleType("offline_only")
        market.__dict__.update(context)
        exec(compile(tree, SOURCE, "exec"), market.__dict__)
        fixtures = dict(market=market)
        exec(compile(suite.replace("from data import market_checks as market", ""), AGE, "exec"), fixtures)
        cases = unittest.defaultTestLoader.loadTestsFromTestCase(fixtures["ResponseAge"])
        result = unittest.TestResult()
        cases.run(result)
        assert result.testsRun == 4 and result.wasSuccessful() and not result.skipped, (
            len(result.failures), len(result.errors))
        print(tag, result.testsRun, "response age methods passed")


if __name__ == "__main__":
    check()
