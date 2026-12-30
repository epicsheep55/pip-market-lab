"""Independent integer-tenths queue arithmetic. No application code executes."""
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path


def _verify_sources():
    folder = Path(__file__).resolve().parents[3] / "steps/screen"
    pins = {
        "before": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
        "strict": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
    }
    for edition, pin in pins.items():
        entry = (folder / edition / "data/entry_quotes.py").read_bytes()
        pipe = (folder / edition / "core/pipeline.py").read_bytes()
        assert sha256(entry).hexdigest() == pin
        assert sha256(pipe).hexdigest() == "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687"
        assert b"routed = await asyncio.gather(*(self._routes(client, tokens[i]" in pipe
        for term in (b"_GAP = 2.1", b"_LEG_SECONDS = 4.5", b"_BATCH_SECONDS = 20",
                     b"pace.due = time.monotonic() + _GAP", b"now < pace.next_alternate",
                     b"start = max(now, pace.due)", b"pace.next_alternate = now + _BATCH_SECONDS",
                     b"start + (2 if entry is None else 1) * _LEG_SECONDS > deadline",
                     b"async with asyncio.timeout(_BATCH_SECONDS), pace.lock:",
                     b"at <= back_at <= now <= at + 12"):
            assert term in entry
        assert (b'raise Unavailable("conflicting route percentage")' in entry) == (edition == "strict")
    return pins


def _batch(order, latency, prior, strict):
    # All three arrive at zero and wait for the same lock. Initial pacing is
    # clear. Only the next-alternate time can carry over from an earlier batch.
    now = due = 0
    next_alternate = prior
    won = "-"
    checks = {}
    requests = []

    def send(name, kind):
        nonlocal now, due
        start = max(now, due)
        if start >= 200:
            return None
        requests.append((name, kind, start))
        due = start + 21
        now = min(200, start + latency)
        return start if now < 200 else None

    for name in order:
        if send(name, "buy") is None:
            break
        if name == "A":
            # 10,000 bps but percent 99. The old buy passed, its sale always
            # failed the target-pool check, consuming no alternate.
            if not strict:
                send(name, "bad_sale")
            continue
        # B and C have a cleanly classified bridge mismatch on the buy.
        # Both have valid replacement buys and a valid sale on those units.
        checks[name] = now
        if now < next_alternate or max(now, due) + 90 > 200:
            continue
        next_alternate = now + 200
        buy = send(name, "alternate")
        sale = send(name, "sale")
        assert buy is not None and sale is not None
        assert now - buy <= 120 and won == "-"
        won = name
    assert all(y[2] - x[2] >= 21 for x, y in zip(requests, requests[1:]))
    assert len([r for r in requests if r[1] == "alternate"]) <= 1
    return won, checks, requests


def check():
    pins = _verify_sources()
    orders = ["".join(o) for o in permutations("ABC")]
    # Expected strings use ABC, ACB, BAC, BCA, CAB, CBA. A dash means neither.
    expected = {
        (1, 0): ("BCBBCC", "BCBBCC"),
        (1, 30): ("BCC-B-", "CBC-B-"),
        (1, 50): ("CBC-B-", "------"),
        (1, 80): ("------", "------"),
        (38, 0): ("--BBCC", "BCBBCC"),
    }
    groups = []
    for (latency, prior), pair in expected.items():
        before, strict = [], []
        for order in orders:
            for changed, result in ((False, before), (True, strict)):
                winner, times, events = _batch(order, latency, prior, changed)
                result.append(winner)
                if order == "ABC" and prior == 50:
                    assert times == ({"B": 22, "C": 43} if changed else {"B": 43, "C": 64})
                if order == "ABC" and latency == 38:
                    assert times["B"] == (76 if changed else 114)
        assert ("".join(before), "".join(strict)) == pair, (latency, prior, before, strict)
        groups.append(dict(latency_seconds=latency/10, retry_cooldown_remaining_seconds=prior/10,
                           before=before, strict=strict,
                           gains=[o for o, a, b in zip(orders, before, strict) if a == "-" != b],
                           losses=[o for o, a, b in zip(orders, before, strict) if a != "-" == b],
                           switched=[o for o, a, b in zip(orders, before, strict) if "-" not in (a, b) and a != b]))
    return dict(pins=pins, paired_scenarios=len(groups)*len(orders), orders=orders, groups=groups,
                model="A fails its sale before and its buy under strict. B and C each require a buy alternate.",
                timing="Simultaneous arrivals, one lock, clear initial pacing and provider, deterministic replies.",
                meaning="A dash means no complete pair. Winners are synthetic quote pairs only. No measured rates.")


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
