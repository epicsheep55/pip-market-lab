"""PIP-389. Static assertions and synthetic milliseconds. Never execute quote code."""
from hashlib import sha256
from pathlib import Path
import json


def _sources():
    screen = Path(__file__).resolve().parents[3] / "steps/screen"
    pins = {
        "before": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
        "strict": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
    }
    gates = []
    for branch, digest in pins.items():
        root = screen / branch
        raw = (root / "data/entry_quotes.py").read_bytes()
        assert sha256(raw).hexdigest() == digest
        src = raw.decode()
        for phrase in ("_GAP = 2.1", "_BATCH_SECONDS = 20", "_LEG_SECONDS = 4.5",
                       "pace.due = time.monotonic() + _GAP",
                       "deadline = time.monotonic() + _BATCH_SECONDS",
                       "async with asyncio.timeout(_BATCH_SECONDS), pace.lock:",
                       "if not at <= back_at <= now <= at + 12:"):
            assert phrase in src
        block = src.split("except _BridgeMismatch as exc:", 1)[1]
        assert ('_screen_metadata(data, src, dst, raw, out, {})' in block) == (branch == 'strict')
        start = block.index("now = time.monotonic()")
        gate = block[start:block.index('retry = "v4"', start)]
        gates.append(gate)
        assert "GAS_USD = 0.02" in (root / "core/models.py").read_text("utf-8")
        assert "gas = GAS_USD if calm else round(GAS_USD + .01, 2)" in (
            root / "agents/trade.py").read_text("utf-8")
        assert "routed = await asyncio.gather(*(self._routes(client" in (
            root / "core/pipeline.py").read_text("utf-8")
    assert gates[0] == gates[1]
    for clause in ("start = max(now, pace.due)", "if impact > MAX_SLIPPAGE_PCT:",
                   "alternate or now < pace.next_alternate",
                   "start + (2 if entry is None else 1) * _LEG_SECONDS > deadline",
                   "latest_age = 12 - (start - now) - _LEG_SECONDS",
                   "entry_impact > MAX_SLIPPAGE_PCT or not 0 <= time.time() - entry_at <= latest_age",
                   "type(gas) not in (float, int) or not 0 <= gas <= .10",
                   'Decimal(minimum) < (Decimal(str(plan.amount)) * Decimal(".95")',
                   '+ 2 * Decimal(str(gas))) * 1_000_000', "pace.next_alternate = now + _BATCH_SECONDS"):
        assert clause in gates[0]


def _sell(now, due, entry, deadline, unlock, minimum, gas):
    """Prerequisites assumed: clean retryable bridge mismatch, first attempt, impacts within cap."""
    start = max(now, due)
    if now < unlock:
        return "alternate_reserved"
    if start + 4500 > deadline:
        return "batch_deadline"
    if now < entry or start - entry + 4500 > 12000:
        return "entry_age"
    if type(gas) is not int or not 0 <= gas <= 100000:
        return "invalid_gas"
    if 20 * (minimum - 2 * gas) < 19 * 500000:
        return "cost"
    return "retry"


def check():
    _sources()
    # Synthetic integer micro-USDC and integer milliseconds, aligned steady clocks.
    for gas, threshold in ((20000, 515000), (30000, 535000)):
        for delta in (-1, 0, 1):
            minimum = threshold + delta
            out = (minimum * 10000 + 9925) // 9926
            assert out * 9926 // 10000 == minimum
            assert minimum * 10000 >= out * 9925
            assert _sell(6300, 7500, 0, 12000, 6300, minimum, gas) == (
                "cost" if delta < 0 else "retry")
    for args, result in (
        ((6300, 7501, 0, 20000, 0), "entry_age"),
        ((7500, 7000, 0, 12000, 7500), "retry"),
        ((7501, 7000, 0, 20000, 0), "entry_age"),
        ((6300, 7500, 0, 11999, 0), "batch_deadline"),
        ((6300, 7500, 0, 12000, 6301), "alternate_reserved"),
    ):
        assert _sell(*args, 515000, 20000) == result

    # Shared client and three simultaneously queued calls, deadline 20s.
    # A's 4.4s buy contradicts an optional percentage, only strict stops there.
    # Before adds A's 3.9s sale. B's sale mismatch is clean and retryable.
    paths = {}
    for branch, a_sale in (("before", 3900), ("strict", 0)):
        b = 4400 + a_sale
        sale = b + 4300
        now = sale + 3100
        due = sale + 2100
        assert now >= due and now - b == 7400
        reason = _sell(now, due, b, 20000, 0, 515000, 20000)
        retry = reason == "retry"
        c = now + 4400 * retry
        finish = c + 2400 + 1600
        assert c >= due and (not retry or c >= now + 2100)
        # Separate alternative: C instead joins a later batch at 22s. Its
        # clean sale mismatch at 25s comes before pacing permits a retry.
        unlock = now + 20000 if retry else 0
        next_gate = _sell(25000, 26500, 22000, 42000, unlock, 515000, 20000)
        paths[branch] = dict(b_buy_ms=b, b_sale_mismatch_ms=now, b_gate=reason,
                             next_alternate_ms=unlock, queued_c_start_ms=c,
                             queued_c_needed_finish_ms=finish, queued_c_fits=finish < 20000,
                             separate_next_batch_gate=next_gate)
    assert paths["before"]["b_gate"] == "batch_deadline" and paths["strict"]["b_gate"] == "retry"
    assert paths["before"]["queued_c_fits"] and not paths["strict"]["queued_c_fits"]
    assert paths["before"]["separate_next_batch_gate"] == "retry"
    assert paths["strict"]["separate_next_batch_gate"] == "alternate_reserved"
    return dict(synthetic=True, principal_micro=500000, minimum_micro_by_gas_micro={
                "20000": 515000, "30000": 535000}, age_plus_wait_max_ms=7500,
                start_to_deadline_min_ms=4500, reservation_ms=20000,
                boundary_checks=11, paths=paths,
                limits="Illustrative eligible bridge mismatch and timings only. No observed retry or quote.")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
