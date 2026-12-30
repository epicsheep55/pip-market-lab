"""Three synthetic candidates sharing one pacing lock. Integer milliseconds, no I/O except pinned source."""
import ast
from hashlib import sha256
import json
from pathlib import Path

root = Path(__file__).resolve().parents[3] / "steps/screen"
pins = {
    "before/data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "strict/data/entry_quotes.py": "b9b7930a2aa183ee7655d90adf9adc81f5956e943dd484919183fa188eeaf496",
    "strict/core/pipeline.py": "0f7c8f9d2bf3f9bc37c0ba3f0b6a4f797208dbccdcf432e1a5aadf6086ec8687",
}
GAP, LIMIT, LEG, RESPONSE = 2100, 20000, 4500, 100


def verify():
    for file, digest in pins.items():
        raw = (root / file).read_bytes()
        assert sha256(raw).hexdigest() == digest
        tree = ast.parse(raw)
        src = ast.unparse(tree)
        if file.endswith("pipeline.py"):
            assert "asyncio.gather" in src and "self._routes(client, tokens[i], book" in src
            continue
        assert all(item in src for item in (
            "_GAP = 2.1", "_BATCH_SECONDS = 20", "_LEG_SECONDS = 4.5",
            "start = max(now, pace.due)", "now < pace.next_alternate",
            "pace.next_alternate = now + _BATCH_SECONDS",
            "deadline = time.monotonic() + _BATCH_SECONDS", "pace.lock:",
            "pace.due = time.monotonic() + _GAP"))
        assert ("_screen_metadata(data, src, dst, raw, out, labels" in src) == file.startswith("strict")


def replay(policy, threshold, a_bad=True, b="good_retry", c="ordinary"):
    # The prior batch has left a decision-time threshold. No additional delays
    # or calls to probe readiness. Each accepted alternate still costs a lookup.
    now = due = 0
    calls, complete, gates = [], [], []

    def send(tag):
        nonlocal now, due
        start = max(now, due)
        due = start + GAP
        now = start + RESPONSE
        assert now < LIMIT
        calls.append((tag, start))
        return start

    for name, case in zip("ABC", ("bad_metadata" if a_bad else "ordinary", b, c)):
        opened = send(name + "_buy")
        if case == "bad_metadata" and policy != "before":
            continue
        sale_retry = case == "sale_retry"
        if sale_retry:
            send(name + "_sale")
        if case in ("good_retry", "bad_retry", "sale_retry"):
            earliest = max(now, due)
            # Narrow alternative: only the final candidate's sale after one saved
            # rejected buy. There is no later candidate in this batch.
            shift = policy == "start" or (policy == "last_sale" and a_bad and name == "C" and sale_retry)
            gate = earliest if shift else now
            eligible = (gate >= threshold and earliest + (1 if sale_retry else 2) * LEG <= LIMIT
                        and (not sale_retry or earliest + LEG <= opened + 12000))
            gates.append(dict(candidate=name, now=now, earliest=earliest,
                              threshold=threshold, eligible=eligible))
            if not eligible:
                continue
            # If dispatch time is used for admission, use it for the next lock too.
            threshold = gate + LIMIT
            retried = send(name + "_retry")
            if case == "bad_retry":
                continue
            if not sale_retry:
                opened = retried
        if not sale_retry:
            send(name + "_sale")
        assert now - opened <= 12000
        if case != "bad_metadata":
            complete.append(name)
    assert sum(tag.endswith("_retry") for tag, _ in calls) <= 1
    assert all(y[1] - x[1] >= GAP for x, y in zip(calls, calls[1:]))
    return dict(valid=complete, requests=len(calls), gates=gates)


def check():
    verify()
    policies = ("before", "strict", "start", "last_sale")
    trials = {
        "recover": dict(threshold=4000),
        "too_early": dict(threshold=4201),
        "displaced": dict(threshold=5000, a_bad=False, b="bad_retry", c="good_retry"),
        "extra": dict(threshold=5000, a_bad=False),
        "last": dict(threshold=10000, b="ordinary", c="sale_retry"),
    }
    cases = {name: [replay(p, **config) for p in policies] for name, config in trials.items()}
    def compare(name, expected):
        assert [("".join(r["valid"]), r["requests"]) for r in cases[name]] == expected
    compare("recover", [("BC", 7), ("C", 4), ("BC", 6), ("C", 4)])
    compare("too_early", [("BC", 7), ("C", 4), ("C", 4), ("C", 4)])
    compare("displaced", [("AC", 6), ("AC", 6), ("A", 5), ("AC", 6)])
    compare("extra", [("AC", 5), ("AC", 5), ("ABC", 7), ("AC", 5)])
    compare("last", [("BC", 7), ("B", 5), ("BC", 6), ("BC", 6)])
    assert replay("start", 4200)["valid"] == ["B", "C"]
    assert replay("start", 4201)["valid"] == ["C"]
    assert replay("before", 4201)["valid"] == ["B", "C"]
    assert all(row[3]["requests"] <= row[0]["requests"] for row in cases.values())
    assert all(set(row[1]["valid"]) <= set(row[3]["valid"]) for row in cases.values())
    return dict(synthetic_batches=5, policies=list(policies), traces=cases,
                gate_boundary_ms=[4200, 4201], latency_ms=RESPONSE,
                assumptions="Single fixed queue. Valid alternate unless labeled bad. Other checks assumed satisfied.",
                decision="Do not replace the response-time gate globally. A failed earlier retry can displace a valid pair.",
                limitation="Last-sale recovery costs one request versus strict and can affect the next batch. Keep missing results if no extra requests are allowed.")


if __name__ == "__main__":
    print(json.dumps(check()))
