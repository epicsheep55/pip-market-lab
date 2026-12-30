"""PIP-444 synthetic integration probes. Does not use the team's data generator."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path


BASE = Path(__file__).resolve().parents[1]
DAY = 86400


def pin(data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def build(f):
    p = f["plan"]
    rows = []
    days = []
    for day in range(p["first"], p["end"], DAY):
        for feed in p["feeds"]:
            for asset in p["assets"]:
                local = []
                for t in range(day, day + DAY, 3600):
                    close = t + 3600
                    local.append(dict(feed=feed, asset=asset, freeze_id=f["plan_pin"],
                                      open=t, close=close, published=close + 1,
                                      received=close + p["max_lag"],
                                      decision=close + p["decision_delay"], revision=1,
                                      final=True, digest=pin(["independent", feed, asset, t])))
                rows.extend(local)
                days.append([feed, asset, day, 1, pin(local)])
    return rows[::-1], dict(batch=p["batch"], plan_pin=f["plan_pin"], days=days)


def check():
    spec = importlib.util.spec_from_file_location("isolator", BASE / "guard.py")
    target = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(target)
    f = json.loads((BASE / "Fixture.json").read_text(encoding="utf-8"))
    p, h = f["plan"], f["ledger"]
    if pin(p) != f["plan_pin"] or pin(h) != f["ledger_pin"]:
        raise ValueError("changed reference pins")
    rows, original = build(f)
    raw = json.dumps(rows)
    op = pin(original)
    seen = {}

    def test(label, ledger, payload=raw, trusted=None):
        try:
            result = target.isolate(p, payload, ledger, original, plan_pin=f["plan_pin"],
                                    ledger_pin=trusted or pin(ledger), original_pin=op,
                                    asof=f["asof"])
        except target.Rejected as exc:
            seen[label] = str(exc)
        else:
            if result["forward_credit"] or result["authorization"] is not False:
                raise ValueError("false credit")
            seen[label] = "synthetic"

    test("reversed_order_at_lag_limit", h)
    edge = p["first"] - p["gap_days"] * DAY
    test("tail_exact_midnight", h | {"exposed": h["exposed"] + [[edge - 1, edge]]})
    test("tail_one_second_past_midnight", h | {"exposed": h["exposed"] + [[edge, edge + 1]]})
    test("apparently_empty_earlier_gap", h | {"exposed": h["exposed"] + [[p["end"], p["end"] + 1]]})
    test("one_second_in_warmup", h | {"exposed": h["exposed"] + [[p["first"], p["first"] + 1]]})
    test("omitted_tail_fixed_pin", h | {"exposed": h["exposed"][:-1]}, trusted=f["ledger_pin"])
    test("missing_one_hour", h, json.dumps(rows[1:]))
    shared = copy.deepcopy(h)
    shared["graph"]["stream-b"] = ["bridge"]
    shared["graph"]["bridge"] = ["stream-a"]
    test("indirectly_shared", shared)
    old = copy.deepcopy(h)
    previous = old["prior"][0][0]
    old["graph"]["stream-b"] = ["bridge"]
    old["graph"]["bridge"] = [previous]
    old["graph"][previous] = []
    test("rejected_batch_ancestor", old)
    return seen


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
