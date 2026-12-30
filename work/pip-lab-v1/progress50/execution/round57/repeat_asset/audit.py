"""Offline retry binding probes. No transport or scheduling code is invoked."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


def _traces():
    src = Path(__file__).resolve().parents[2] / "round49/fixtures.py"
    assert sha256(src.read_bytes()).hexdigest() == "6036d60242e02163556bf0892a4e6406b1cc75530f5e68600456ea1898f0a786"
    examples = run_path(str(src))["examples"]
    for name, batch, _ in examples():
        if name in ("warm_nonfinite", "original_sale_retry"):
            yield deepcopy(batch)


def _edit(event, change):
    body = json.loads(event["body"])
    change(body)
    event["body"] = json.dumps(body, separators=(",", ":"), allow_nan=False).encode()


def _output(event, raw):
    minimum = (raw * 9926 + 9999) // 10000
    def change(body):
        body["outAmount"] = str(raw)
        body["routePlan"][-1]["swapInfo"]["outAmount"] = str(raw)
        body["otherAmountThreshold"] = str(minimum)
    _edit(event, change)
    return minimum


def _input(event, raw):
    def change(body):
        body["inAmount"] = str(raw)
        body["routePlan"][0]["swapInfo"]["inAmount"] = str(raw)
    event["raw"] = raw
    _edit(event, change)


def check(fixture, seal, adapt):
    totals = dict(original=0, selected=0, malformed_predecessor=0, stale_pin=0,
                  wrong_selection=0, timing=0, interleaving=0, repeated=0)

    def probe(batch, group, *, good=False, global_hold=False, prior=None):
        frozen = deepcopy(batch)
        out = adapt(batch, seal(batch) if prior is None else prior)
        assert batch == frozen and out["calls"] == out["delay_ms"] == 0
        assert out["live_authority"] is out["admissible"] is False
        assert out["verified_trades"] == out["official_credit"] == 0
        rows = out["rows"]
        assert type(rows) is list and (len(rows) == 3 or global_hold and not rows), group
        for i, row in enumerate(rows):
            assert row["state"] in ("unavailable", "pair_incomplete", "provisional")
            assert type(row["reasons"]) is list and row["reasons"]
            if row["body_ok"]:
                assert row["kept"] is True
                c = batch["candidates"][i]
                assert row["amounts"] == {"principal": str(c["principal"]), "units": str(c["tokens"]),
                                          "back": str(c["back"])}
            else:
                assert row.get("amounts") is None
        if rows:
            assert rows[2]["body_ok"] is good, group
            if not global_hold:
                # The sale-retry trace has two unrelated good pairs. In the
                # buy-retry trace neither earlier row had a strict pair.
                unaffected = batch["candidates"][2]["sale"] == 6
                assert [r["body_ok"] for r in rows[:2]] == [unaffected, unaffected], group
        totals[group] += 1

    for batch in _traces():
        c = batch["candidates"][2]
        buy, sale = c["buy"], c["sale"]
        side = "buy" if sale == 5 else "sale"
        chosen = c[side]
        prev = chosen - 1
        assert (buy, sale) in ((4, 5), (4, 6))
        assert batch["events"][chosen]["phase"] == side + "_retry"
        assert batch["events"][prev]["phase"] == side
        assert (c["tokens"], c["back"]) == (992600, 486374 if sale == 5 else 516152)
        probe(batch, "original", good=True)
        pin = seal(batch)

        # A different selected amount must follow the accepted payload alone.
        t = deepcopy(batch)
        if side == "buy":
            lot = _output(t["events"][buy], 1100000)
            assert lot == 1091860
            t["candidates"][2]["tokens"] = lot
            _input(t["events"][sale], lot)
        else:
            back = _output(t["events"][sale], 530000)
            assert back == 526078
            t["candidates"][2]["back"] = back
        probe(t, "selected", good=True)
        probe(t, "stale_pin", global_hold=True, prior=pin)
        t["candidates"][2].update(tokens=c["tokens"], back=c["back"])
        probe(t, "wrong_selection")

        for mutate in ("percent", "quantity", "broken"):
            t = deepcopy(batch)
            predecessor = t["events"][prev]
            if mutate == "percent":
                _edit(predecessor, lambda d: d["routePlan"][0].update(percent=99))
            elif mutate == "quantity":
                _edit(predecessor, lambda d: d.update(inAmount="1"))
            else:
                predecessor["body"] = predecessor["body"][:-1]
            probe(t, "malformed_predecessor")
        t = deepcopy(batch)
        t["candidates"][2][side] = prev
        probe(t, "wrong_selection", global_hold=True)

        # A late reply may not be supplied by the discarded predecessor.
        t = deepcopy(batch)
        shift = 20001 - t["events"][-1]["end_ms"]
        for e in t["events"]:
            e["start_ms"] += shift
            e["end_ms"] += shift
        probe(t, "timing", global_hold=True)
        t = deepcopy(batch)
        t["events"][chosen]["end_ms"] = None
        probe(t, "timing", global_hold=True)

        # Insert another candidate between rejected and accepted attempts.
        # Use evenly spaced synthetic slots and remap selected references.
        t = deepcopy(batch)
        order = [0, 1, 3, 2, 4, 5] if side == "buy" else [0, 1, 4, 5, 2, 3, 6]
        t["events"] = [deepcopy(batch["events"][j]) for j in order]
        for i, e in enumerate(t["events"]):
            e.update(seq=i, start_ms=2100*i, end_ms=2100*i+100)
        for item in t["candidates"]:
            for key in ("buy", "sale"):
                if item[key] is not None:
                    item[key] = order.index(item[key])
        probe(t, "interleaving", global_hold=True)
        probe(batch, "repeated", good=True, prior=pin)

    assert totals == dict(original=2, selected=2, malformed_predecessor=6, stale_pin=2,
                          wrong_selection=4, timing=4, interleaving=2, repeated=2)
    return dict(total=sum(totals.values()), counts=totals, calls=0, delay_ms=0, official_credit=0)
