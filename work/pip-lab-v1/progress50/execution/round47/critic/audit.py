"""PIP-389. Static timing invariants and independent synthetic counterexamples.

No staged code runs. All arithmetic uses integer tenths of a second.
The witness assumes simultaneous enrollment, one idle client, FIFO A/B/C,
no cooldown, an aligned wall clock and monotonic clock, and prompt cancellation.
"""
import ast
import json
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "steps/screen"
PINS = {
    "before": ("2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
               "7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"),
    "strict": ("b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
               "c011c57e01d52075f7c1c55033015cfb5664b20c586e23f599b4cc20f85e603b"),
}
PIPE = "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687"


def read(version, name, pin):
    raw = (ROOT / version / name).read_bytes()
    assert sha256(raw).hexdigest() == pin
    return ast.parse(raw)


def unit(tree, name):
    node, = [f for f in tree.body if getattr(f, "name", None) == name]
    return ast.unparse(node)


def ordered(text, *snippets):
    cursor = 0
    for part in snippets:
        cursor = text.index(part, cursor) + len(part)


def static(version):
    entry, market = PINS[version]
    tree = read(version, "data/entry_quotes.py", entry)
    transport = unit(read(version, "data/market_checks.py", market), "_request")
    pipeline = ast.unparse(read(version, "core/pipeline.py", PIPE))
    assert "asyncio.gather(*(self._routes(client, tokens[i], book, defer=i in deferred) for i in order))" in pipeline
    assert "_PACING: WeakKeyDictionary = WeakKeyDictionary()" in ast.unparse(tree)
    pace = unit(tree, "_Pace")
    ordered(pace, "field(default_factory=asyncio.Lock)", "due: float = 0", "next_alternate: float = 0")
    order = unit(tree, "enrich_quotes")
    leg = unit(tree, "_leg")
    ordered(order, "pace = _PACING.setdefault(client, _Pace())",
            "deadline = time.monotonic() + _BATCH_SECONDS",
            "async with asyncio.timeout(_BATCH_SECONDS), pace.lock:",
            "await _leg(client, pace, c, USDC, c.mint", "if impact > MAX_SLIPPAGE_PCT:",
            "exit quote skipped", "await _leg(client, pace, c, c.mint, USDC, tokens",
            "if not at <= back_at <= now <= at + 12:", "except TimeoutError:")
    assert order.count("await _leg(") == 2
    ordered(leg, "if time.monotonic() < _COOL.get(client", "wait = pace.due - time.monotonic()",
            "await asyncio.sleep(wait)", "pace.due = time.monotonic() + _GAP", "at = time.time()",
            "await _request(client, 'GET', QUOTE", "except _BridgeMismatch as exc:",
            "now = time.monotonic()", "start = max(now, pace.due)",
            "if impact > MAX_SLIPPAGE_PCT:", "alternate or now < pace.next_alternate",
            "start + (2 if entry is None else 1) * _LEG_SECONDS > deadline",
            "latest_age = 12 - (start - now) - _LEG_SECONDS",
            "0 <= time.time() - entry_at <= latest_age", "Decimal(minimum) <",
            "pace.next_alternate = now + _BATCH_SECONDS", "return await _leg(",
            "deadline=deadline", "alternate=retry")
    assert leg.count("await _leg(") == 1
    branch = leg.split("except _BridgeMismatch as exc:", 1)[1].split("now = time.monotonic()", 1)[0]
    assert ("_screen_metadata(data, src, dst, raw, out, {})" in branch) == (version == "strict")
    ordered(transport, "_COOL.setdefault(client, {})", "asyncio.timeout(4.5)", "timeout=4",
            "follow_redirects=False", "if r.status_code == 429:")
    values = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
              if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
              and n.targets[0].id in {"_GAP", "_BATCH_SECONDS", "_LEG_SECONDS"}}
    assert values == {"_GAP": 2.1, "_BATCH_SECONDS": 20, "_LEG_SECONDS": 4.5}
    return [round(values[k] * 10) for k in ("_GAP", "_BATCH_SECONDS", "_LEG_SECONDS")]


def check():
    gap, batch, leg = static("before")
    assert static("strict") == [gap, batch, leg]

    def eligible(now, due, reserved_until=0, *, buy_start=None):
        # Necessary scheduling gates only. Assume permitted detour, impact and fee gates.
        first = max(now, due)
        needed = 2 if buy_start is None else 1
        return (now >= reserved_until and first + needed * leg <= batch
                and (buy_start is None or first - buy_start <= 120 - leg))

    assert eligible(110,110) and not eligible(110,111)
    assert eligible(155,155,buy_start=90) and not eligible(156,156,buy_start=90)
    assert eligible(75,59,buy_start=0) and not eligible(76,59,buy_start=0)
    assert not eligible(30,40,31)  # reservation checked at decision, not eventual start
    assert eligible(31,40,31)

    # Closed-form time witness, independent of any general replay engine.
    # A: detour plus contradictory optional fee metadata. Before may retry,
    # strict must reject before reservation. A's hypothetical retry exceeds
    # the impact limit on entry, so neither version completes A.
    # B: individually valid detour. C: direct pair. All other checks assumed met.
    a_done, short, slow = 30, 1, 38
    assert max(a_done, short, slow) < 40 < leg
    assert eligible(a_done, gap)
    old_retry = max(a_done, gap)
    old_b = max(old_retry + short, old_retry + gap)
    assert not eligible(old_b + short, old_b + gap, a_done + batch)
    old_c = old_b + max(short, gap)
    old_sale, old_done = old_c + slow, old_c + 2 * slow
    assert old_done < batch and old_done - old_c < 120
    b = max(a_done, gap)
    assert eligible(b + short, b + gap)
    replacement = b + max(short, gap)
    b_sale, b_done = replacement + slow, replacement + 2 * slow
    assert b_done - replacement < 120 and b_done < batch
    new_c = b_done
    new_sale, if_unbounded = new_c + slow, new_c + 2 * slow
    assert new_sale < batch < if_unbounded
    old = [0, old_retry, old_b, old_c, old_sale]
    new = [0, b, replacement, b_sale, new_c, new_sale]
    assert (old, old_done) == ([0,30,51,72,110],148)
    assert (new, if_unbounded) == ([0,30,51,89,127,165],203)
    assert all(y-x >= gap for seq in (old,new) for x,y in zip(seq,seq[1:]))

    # Tight upper bound for simultaneous requests. No second reservation
    # before even the earliest reservation plus 20 seconds can mature.
    # A detour, A replacement, A sale, B pair, C pair. Each takes 0.1 s.
    starts = [i * gap for i in range(7)]
    assert eligible(short, gap) and starts[-1] + short < batch
    assert all(starts[j] + short - starts[i] <= 120 for i,j in ((1,2),(3,4),(5,6)))
    assert all(not eligible(t, t, batch, buy_start=t - 30) for t in range(30, batch))
    # A fresh replacement sale can fail after taking the same time. The
    # alternate stays spent and C still times out. No guarantee of equal yield.
    failed_sale = {"B_rejected_at": b_done, "C_timeout": batch, "completed_pairs": []}
    assert failed_sale["B_rejected_at"] < new_sale < batch < if_unbounded
    # On a later, independently enrolled trio, a carried reservation can
    # exclude a retry despite an otherwise idle lock. This isn't a global cap.
    assert not eligible(short, gap, batch - 5)
    return {
        "units": "tenths of a second", "gap": gap, "candidate_timeout": batch,
        "request_timeout": leg, "http_per_operation": 40,
        "latest_retry_start": {"entry": batch-2*leg, "exit": batch-leg, "exit_since_buy": 120-leg},
        "simultaneous_one_client_max_requests": 7, "tight_witness_starts": starts,
        "before": {"starts": old, "alternate": "A", "completed_pairs": ["C"], "C_done": old_done},
        "strict": {"starts": new, "alternate": "B", "completed_pairs": ["B"], "B_done": b_done,
                   "C_timeout": batch, "C_would_finish": if_unbounded},
        "lost_pair": "C", "new_pair_from_fresh_requests": "B", "same_response_promotions": 0,
        "strict_variant_if_B_sale_invalid": failed_sale,
        "limits": "Conditional timing witness only. No real responses, approvals or vote changes. "
                  "Shared client state can persist across batches. Staggered deadlines, other clients, "
                  "cooldown, late cancellation and wall-clock shifts require separate analysis.",
    }


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
