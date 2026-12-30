"""Blinded public discovery replay. Python 3.12 -B -I with project packages."""
import ast
import asyncio
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
STAGE = HERE.parents[1] / "operator/trial01"
PINS = {
    "data/feeds.py": "0d1c448dc3fc08cda11ae348a62c313fdb02c5df9d76a1cced68a4cbf4bfaf03",
    "data/evidence.py": "3bcaf8eabb82ac15178cbd616a6b300d02aee6adf16ed8da49e578bc3903f40b",
    "data/gecko_window.py": "86bfae8b02e56c2a64db14774d22202a8d0c5f168e285e620d0ac8f60871cab0",
    "data/discovery.py": "99f8231a9b95a6a28fb65c566d992a8312ab85fc2044f771068b0cf61b263d74",
    "data/volume_windows.py": "899ff4517eefa74a8d108e7636b891c8fcc73ba8f3a08fa41bcfbec1fd4fa827",
    "data/review_memory.py": "19799233d57dd5198de0454b4f9bab27544c0b4469412d7ab3d245b877e2afb6",
    "data/market_checks.py": "3112a83f42c7d31e0ff2592835ccc005e1e4bc6d3351692b46f90a4f53818a76",
}
PIN = "97d23ca0102c9d3fcd1b55a1960297a5680ac3cc86be4ad728b1965b82fb6f2c"


async def state_guards(fixture):
    """Operator supplies the client. Missing or duplicate scan positions cannot trigger a read."""
    import httpx
    from data import feeds
    case = fixture["Local"]({})
    case.now = int(feeds.time.time())
    discover = runpy.run_path(str(HERE / "discover.py"))["discover"]
    seen = {}
    async with httpx.AsyncClient(transport=httpx.MockTransport(case.reply), trust_env=False) as client:
        with patch.object(feeds, "market_client", side_effect=AssertionError("unexpected client")):
            candidate, _ = await discover(client, 1, seen)
            assert not candidate
            count = len(case.calls)
            assert count == 3
            for wrong in ((client, 1, seen), (client, 3, seen), (client, True, seen),
                          (object(), 2, seen), (client, 2, {}), (client, 13, seen)):
                try:
                    await discover(*wrong)
                except ValueError:
                    continue
                raise AssertionError("wrong session accepted")
            assert len(case.calls) == count
    return {"rejected_before_read": 6, "helper_clients_created": 0}


def verify():
    assert sys.version_info[:2] == (3, 12) and __debug__
    for name, pin in PINS.items():
        assert sha256((STAGE / name).read_bytes()).hexdigest() == pin, name
    helper = (HERE / "discover.py").read_bytes()
    assert sha256(helper).hexdigest() == PIN
    calls = {ast.unparse(n.func).split(".")[-1] for n in ast.walk(ast.parse(helper))
             if isinstance(n, ast.Call)}
    assert not calls.intersection({"MarketFeeds", "market_client", "scan", "_market", "Pipeline",
                                   "enrich", "open", "getenv", "_inspect", "create_task"})
    critic = runpy.run_path(str(HERE / "critic/check.py"))
    baseline = runpy.run_path(str(HERE / "months/verify.py"))
    async def compare():
        repeat = await baseline["replay"]()
        challenge = await critic["verify_async"]()
        guards = await state_guards(critic)
        return {"helper_sha256": PIN, "order": repeat, "adverse": challenge, "session": guards}
    with asyncio.Runner(loop_factory=critic["InertLoop"]) as runner:
        return runner.run(compare())


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Verification requires assertions enabled")
    print(json.dumps(verify(), sort_keys=True))
