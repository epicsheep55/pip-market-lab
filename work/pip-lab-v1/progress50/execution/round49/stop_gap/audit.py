"""PIP-394. Read completed synthetic records only. No replay, transport, or new observations."""
import ast
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCREEN = HERE.parents[2] / "steps/screen"
TRACES = HERE.parents[1] / "round47/Traces.json"
PINS = {
    "before": ("2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
               "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"),
    "strict": ("b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
               "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b"),
}


def _read(path, pin):
    assert path.resolve() == path
    data = path.read_bytes()
    assert sha256(data).hexdigest() == pin
    return data


def _frozen():
    for version, digests in PINS.items():
        p = SCREEN / version
        entry, market = (ast.unparse(ast.parse(_read(p / "data" / name, digest))) for name, digest
                         in zip(("entry_quotes.py", "market_checks.py"), digests, strict=True))
        assert "_GAP = 2.1" in entry and "_BATCH_SECONDS = 20" in entry and "_LEG_SECONDS = 4.5" in entry
        assert "async with asyncio.timeout(_BATCH_SECONDS), pace.lock:" in entry
        assert "at <= back_at <= now <= at + 12" in entry
        assert "asyncio.timeout(4.5)" in market and "r.status_code == 429" in market
        assert "min(86400, max(10, delay))" in market
        proof = _read(p / "agents/proof.py", "74afc5072b27fc5fb59e7aea0496df0a4a4b761b118e0614c2654a8bf25bf82b")
        common = _read(p / "agents/common.py", "5c04527e02e06b2bd8e5db500ade250de33ab10a4bf2a0ffdc930987e81115e1")
        assert b"QUOTE_TTL = 60" in proof and b"0 <= c.exit_quote_at - c.quote_at <= 12" in proof
        assert b"0 <= now - stamp <= limit" in common
    return json.loads(_read(TRACES, "290e995e2d45ce613a88ff76d2c02ffafb66fe035e5ceb180a8c6ee9556a9e8c"),
                      parse_float=Decimal)


def _eligible(buy, buy_end, sale, sale_end):
    # Common synthetic ms clock. A review at a later wall time is unavailable.
    return (all(type(t) is int for t in (buy, buy_end, sale, sale_end))
            and 0 <= buy <= buy_end <= sale <= sale_end < 20000
            and sale - buy >= 2100 and buy_end - buy < 4500
            and sale_end - sale < 4500 and sale_end - buy <= 12000)


def _prior():
    trace = _frozen()
    controls = trace["controls"]
    assert controls["rate_limit"]["complete"] == [] and controls["rate_limit"]["n"] == 1
    assert controls["no_reset"]["complete"] == ["A", "B"] and controls["no_reset"]["end"] == 20
    assert "A" not in controls["hard_leg_limit"]["complete"]
    saved = trace["failed_experiments"]["missed_rate_limit"]["strict"]
    assert saved["status"]["B"] == "entry rate limited" and saved["complete"] == []
    assert len(saved["calls"][-1]) == 4  # A timestamp alone is not a successful response.
    pairs = aborted = batches = 0
    for key, case in trace["cases"].items():
        variants = [case] if key == "prior_pair_queue" else case.values()
        for run in variants:
            batches += 1
            for call in run["calls"]:
                if len(call) == 3:
                    aborted += 1
                    assert call[0] not in run["complete"] and call[0] not in run["minima"]
            for name in run["complete"]:
                calls = [c for c in run["calls"] if c[0] == name]
                buy, sale = [[c for c in calls if c[1].startswith(leg)][-1] for leg in ("buy", "sale")]
                assert len(buy) == len(sale) == 4 and run["status"][name] == "verified"
                times = [1000 * t for t in (*buy[2:], *sale[2:])]
                assert all(int(n) == n for n in times) and _eligible(*map(int, times))
                pairs += 1
    assert batches == 14 and aborted == 4
    return dict(saved_batches=batches, saved_completed_pairs=pairs, saved_aborted_legs=aborted)


def check(fixture, seal, review):
    facts = _prior()
    # C's earliest legal start is 8,400. A full 12s would miss the batch cutoff.
    # Isolate that inequality using separate synthetic times, never shifting the saved rows.
    assert _eligible(0, 100, 8000, 12000)
    assert not _eligible(0, 100, 8000, 12001)
    n = kept = 0

    def expect(t, ok):
        nonlocal n, kept
        out = review(t, seal(t))
        assert out["calls"] == out["delay_ms"] == 0
        if ok:
            assert out["kept"] == [c["id"] for c in t["candidates"]] and not out["held"]
        else:
            assert "C" not in out["kept"]
        n += 1
        kept += int(ok)

    # Original synthetic pairs are sealed AFTER changing the timestamps.
    cases = [
        (8400, 8500, 10500, 10600, True),
        (8400, 12899, 12900, 13000, True),
        (8400, 12900, 12901, 13001, False),
        (8400, 12901, 12902, 13002, False),
        (8400, 8500, 10500, 14999, True),
        (8400, 8500, 10500, 15000, False),
        (8400, 8500, 10500, 15001, False),
        (8400, 8500, 16000, 19999, True),
        (8400, 8500, 16000, 20000, False),
        (8400, 8500, 16000, 20001, False),
        (8400, 8500, 16500, 20401, False),
        (8400, 8399, 10500, 10600, False),
        (8400, 8500, 10500, 10499, False),
        (8400, 8500, 8300, 8350, False),
        (8400, 10501, 10500, 10600, False),
        (8400, 8500, 10499, 10600, False),
        (8400, 8500, 10500, None, False),
    ]
    for buy, buy_end, sale, sale_end, ok in cases:
        assert _eligible(buy, buy_end, sale, sale_end) == ok
        t = fixture()
        entry, exit_leg = t["events"][4:6]
        assert entry["candidate"] == exit_leg["candidate"] == "C"
        entry.update(start_ms=buy, end_ms=buy_end)
        exit_leg.update(start_ms=sale, end_ms=sale_end)
        expect(t, ok)
    for code in (429, None):
        t = fixture()
        t["candidates"][2]["complete"] = False
        t["events"][5].update(code=code, body=None, end_ms=10600 if code else None)
        expect(t, False)
    # Bound test only. The extra time between legs is not a claim about an observed scheduler.
    for end in (11999, 12000, 12001):
        t = fixture()
        t["candidates"] = t["candidates"][2:]
        t["events"] = t["events"][4:]
        t["candidates"][0].update(buy=0, sale=1)
        t["events"][0].update(seq=0, start_ms=0, end_ms=100)
        t["events"][1].update(seq=1, start_ms=8000, end_ms=end)
        expect(t, end <= 12000)
    return dict(**facts, helper_cases=n, kept_controls=kept, held_cases=n-kept,
                isolated_12s_checks=2, assessment_time_supplied=False)


if __name__ == "__main__":
    import sys
    assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    assert sys.version_info[:2] == (3, 12)
    print(json.dumps(_prior(), sort_keys=True))
