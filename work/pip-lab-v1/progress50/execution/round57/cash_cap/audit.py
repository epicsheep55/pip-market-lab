"""Static census of PIP-394 fixture bindings. No request, harness or receipt replay."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

_BASE = Path(__file__).resolve().parents[2] / "round49"


def _read(file, pin):
    path = _BASE / file
    if path.resolve(strict=True) != path:
        raise ValueError("redirected source")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != pin:
        raise ValueError("unexpected static input")
    return raw


def _binding(batch):
    def digest(value):
        assert type(value) is bytes
        return dict(sha256=sha256(value).hexdigest(), byte_count=len(value))
    wire = json.dumps(batch, default=digest, separators=(",", ":"), sort_keys=True, allow_nan=False)
    return sha256(b"PIP394/closed-reference/1\0" + wire.encode("ascii")).hexdigest()


def _reject(_):
    raise ValueError("nonfinite value")


def _selected(quote, event, units):
    assert set(quote) == set(("inputMint outputMint inAmount outAmount otherAmountThreshold slippageBps "
                              "router swapMode priceImpact routePlan").split())
    assert quote["inputMint"] == event["src"] and quote["outputMint"] == event["dst"]
    assert quote["inAmount"] == str(event["raw"])
    assert quote["otherAmountThreshold"] == str(units)
    assert quote["slippageBps"] == event["slip_bps"] == 74
    assert (int(quote["outAmount"]) * 9926 + 9999) // 10000 == units


def check():
    if not __debug__:
        raise ValueError("assertions required")
    report = json.loads(_read("Results.json", "aef6c1a80d13cbcf4183a69b83b86876bba9a2873f71e0c6b70adfb0fad239b0"))
    assert report["synthetic_only"] is True and not report["live_authority"]
    assert report["calls_added"] == report["verified_trades"] == 0
    pins = json.loads(_read("Pins.json", report["pins_sha256"]["Pins.json"]))
    # Only the sealed, data-only fixture builder is evaluated. No former reader or test runs.
    builder = _read("fixtures.py", report["pins_sha256"]["fixtures.py"])
    namespace = {}
    exec(compile(builder, "<synthetic fixture definitions>", "exec"), namespace)
    seen = set()
    counts, phases, codes, minima, selected = (Counter() for _ in range(5))
    for key, batch, expected in namespace["examples"]():
        assert key not in seen and _binding(batch) == pins[key]
        seen.add(key)
        case = report["examples"][key]
        events, slots = batch["events"], batch["candidates"]
        assert set(batch) == {"batch", "candidates", "events"}
        assert len(events) == case["starts"] and len(slots) == 3
        assert case["original"] == [c["id"] for c in slots if c["complete"]]
        assert list(expected) == case["retained"]
        assert set(case["minima"]) == set(case["retained"]) <= set(case["original"])
        assert len(set(case["retained"])) == len(case["retained"])
        counts["slots"] += len(slots)
        bound = set()
        for position, event in enumerate(events):
            assert set(event) == set("seq candidate phase start_ms end_ms code src dst raw slip_bps body".split())
            assert type(event["seq"]) is int and event["seq"] == position
            assert type(event["start_ms"]) is int and 0 <= event["start_ms"] < 20000
            assert (event["start_ms"] == 0) == (position == 0)
            assert event["slip_bps"] == 74 and type(event["raw"]) is int
            assert event["raw"] == (500000 if event["phase"].startswith("buy") else 992600)
            assert (event["end_ms"] is None) == (event["code"] is None)
            if event["end_ms"] is not None:
                assert event["start_ms"] <= event["end_ms"] <= 20000
            assert (event["body"] is None) == (event["code"] != 200)
            phases[event["phase"]] += 1
            codes[event["code"]] += 1
            counts["start_zero"] += event["start_ms"] == 0
            counts["end_known"] += event["end_ms"] is not None
        for c in slots:
            assert set(c) == set("id mint pool principal tokens back buy sale complete".split())
            assert c["principal"] == 500000
            if not c["complete"]:
                assert all(c[k] is None for k in ("buy", "sale", "tokens", "back"))
                continue
            assert all(type(c[k]) is int for k in ("buy", "sale"))
            assert 0 <= c["buy"] < c["sale"] < len(events)
            assert not bound.intersection((c["buy"], c["sale"]))
            bound.update((c["buy"], c["sale"]))
            buy, sale = events[c["buy"]], events[c["sale"]]
            assert buy["candidate"] == sale["candidate"] == c["id"]
            assert buy["phase"] in ("buy", "buy_retry") and sale["phase"] in ("sale", "sale_retry")
            assert buy["code"] == sale["code"] == 200 and buy["end_ms"] <= sale["start_ms"]
            assert sale["end_ms"] - buy["start_ms"] <= 12000
            assert buy["dst"] == sale["src"] == c["mint"] and buy["src"] == sale["dst"]
            assert buy["raw"] == c["principal"] and sale["raw"] == c["tokens"] == 992600
            counts["bound"] += 1
            counts["bound_zero"] += buy["start_ms"] == 0
            if c["id"] not in case["retained"]:
                continue
            stored = case["minima"][c["id"]]
            assert stored == dict(micro_usdc=str(c["back"]), token_units=str(c["tokens"]))
            _selected(json.loads(buy["body"], parse_constant=_reject), buy, c["tokens"])
            _selected(json.loads(sale["body"], parse_constant=_reject), sale, c["back"])
            selected.update((buy["phase"], sale["phase"]))
            minima[c["back"]] += 1
            counts["kept_zero"] += buy["start_ms"] == 0
    assert seen == set(pins) == set(report["examples"]) and len(seen) == 8
    assert phases == {"buy": 22, "buy_retry": 3, "sale": 16, "sale_retry": 1}
    assert sum(phases.values()) == report["original_starts"] == 42
    assert codes == {200: 40, 429: 1, None: 1}
    assert counts == dict(slots=24, bound=15, start_zero=8, bound_zero=5, kept_zero=3, end_known=41)
    assert selected == {"buy": 12, "buy_retry": 1, "sale": 12, "sale_retry": 1}
    assert minima == {486374: 11, 516152: 2}
    assert counts["bound"] == report["completed_original_pairs"]
    assert minima.total() == report["retained"] == 13
    assert counts["bound"] - minima.total() == report["withheld_completed"] == 2
    return dict(batches=len(seen), slots=counts["slots"], starts=phases.total(),
                buy_starts=phases["buy"] + phases["buy_retry"], sale_starts=phases["sale"] + phases["sale_retry"],
                responses_200=codes[200], rate_limited=codes[429], no_status=codes[None], missing_bodies=2,
                unbound_slots=counts["slots"]-counts["bound"], completed_pairs=counts["bound"],
                withheld_pairs=counts["bound"]-minima.total(), retained_pairs=minima.total(), retained_events=selected.total(),
                selected_buy_retry=selected["buy_retry"], selected_sale_retry=selected["sale_retry"],
                principal=500000, raw_units=992600, minimum_counts={str(k): v for k, v in sorted(minima.items())},
                requested_bps=74, reported_bps=74, relative_zero_starts=counts["start_zero"],
                relative_zero_retained_buys=counts["kept_zero"], known_relative_ends=counts["end_known"],
                absolute_times=0, explicit_expiries=0, independent_receipts=0, admissible=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
