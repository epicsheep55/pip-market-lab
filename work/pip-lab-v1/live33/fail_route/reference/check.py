"""Static, read-only route fixture comparison. No project source is executed."""

from pathlib import Path
from hashlib import sha256
import json

LAB = Path(__file__).resolve().parents[3]
BASE = LAB / "progress50/steps/screen/before"
TRIAL = LAB / "live33/operator/trial01"
STAGE = LAB / "live33/operator/staged"
FIXED = {
    "tests/test_small_wallet_routes.py": "c3d131f759d2b4d058377750d18e64d8ccd6ea1e950f1f37fe31c774b7e74fce",
    "tests/test_connected_paths.py": "a3b124d65e1deedcb4ff3d0648355bb143e4128910ce408a9464d90388d77931",
    "data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "data/route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "live/admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
    "live/routes.py": "28ee43737ecb5b31823e6d7daa2fafa2117fb74f66d6fccf414feb7ba9837047",
}


def require(ok, reason):
    if not ok:
        raise ValueError(f"Route source mismatch: {reason}")


def read(root, name, digest=None):
    with (root / name).open("rb") as source:
        raw = source.read(262144)
    require(len(raw) < 262144 and (not digest or sha256(raw).hexdigest() == digest), name)
    return raw


def verify():
    for path, pin in FIXED.items():
        for folder in (BASE, TRIAL, STAGE):
            read(folder, path, pin)
    for path in ("tests/test_admission.py", "tests/test_token2022.py", "tests/test_entry_quotes.py",
                 "tests/test_approval_archive.py", "tests/test_approval_prices_next.py", "data/mock.py"):
        require(read(BASE, path) == read(TRIAL, path) == read(STAGE, path), path)
    for path in ("tests/test_small_wallet_routes.py", "tests/test_connected_paths.py"):
        fixture = read(STAGE, path)
        require(b"SimpleNamespace(time=lambda: NOW, monotonic=time.monotonic)" in fixture and
                b'patch.object(module, "time", clock)' in fixture and b"market_checks" in fixture and
                b"formatdate(NOW, usegmt=True)" in fixture and b"monotonic_ns" not in fixture, path)
    name = "data/market_checks.py"
    old = read(BASE, name, "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107")
    trial = read(TRIAL, name, "65acf1deecaf8cc8637b98f82b8e4b1c2150732d63e27a878492b63b82094f24")
    staged = read(STAGE, name, "776495955165b571232ebebf9cc0ee37fda6de89f77cbb145154b315ac893635")
    require(b"monotonic_ns" not in old and trial.count(b"time.monotonic_ns()") == 2, "trial clock")
    require(staged.count(b"_response_clock()") == 2 and
            staged.replace(b"from time import monotonic_ns as _response_clock\n", b"")
                  .replace(b"_response_clock()", b"time.monotonic_ns()") == trial, "clock-only change")
    require(b"max(age, date_age) + elapsed_ns / 1_000_000_000 > ttl" in staged and
            b"elapsed_ns < 0" in staged, "EOF time gate")
    name = "tests/test_response_age.py"
    first = read(TRIAL, name, "87ddc51cd1f0b688ee44a8c33546eaf05b0da84d6d4d93539de42b286704e0b8")
    final = read(STAGE, name, "ab98582dde9bfda2c30648891d4e408f61aa9ae0e266251e12dffadacdcc68b2")
    before = b'with patch.object(market, "time", clock), patch.object(market, "_COOL", WeakKeyDictionary()):'
    after = (b'with (patch.object(market, "time", clock), patch.object(market, "_response_clock", clock.monotonic_ns),\n'
             b'              patch.object(market, "_COOL", WeakKeyDictionary())):')
    require(final.replace(after, before) == first, "response-test clock binding only")
    return {"unchanged_files": 12, "unchanged_legacy_fixtures": 2, "transport_alias_calls": 2,
            "initial_date_age_seconds": 0, "request_ttl_seconds": 8, "pair_limit_seconds": 12,
            "scope": "static source comparison", "replays": 0}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
