"""PIP-415. Static comparison of the two contracts. No trace or reader execution."""
import ast
from hashlib import sha256
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[2]
PINS = {
    "round57/Contract.md": "74d66ae0e119a4741e7496106c5fc4dc77cdcf0ca81301b8be5d09af8b2f5292",
    "round49/shadow.py": "e4bff757c4aba5b8e122d3b0a1f17a7e143041aa3f07f75acefe09070e707542",
    "round49/predicates.py": "95bcfbd8336c8a1285976256120b398d2eae225a110b39ce8d69a658ec6285ce",
    "round55/disposition.py": "52ec72667f6b5dc4d5933eafe050e73840a0c2f279bbc04292fcc126857281a1",
}
ANCHORS = {
    "round57/Contract.md": {
        3: "74 requested basis points and the earlier responder tolerance up to 75",
        5: "No agent may use a second receipt generated from the same input as confirmation",
    },
    "round49/shadow.py": {
        21: "Never authenticates its author", 58: "0 <= start < 20000",
        72: 'candidate["complete"] is True', 74: 'candidate["principal"] == 500000',
        88: "begin <= end < min(20000, begin+4500)", 89: 'e["code"] == 200',
        92: 'e["slip_bps"] == 74', 93: 'events[sale]["end_ms"] - events[buy]["start_ms"] <= 12000',
        107: 'lot == candidate["tokens"]', 109: 'minimum == candidate["back"]',
        117: "pin == seal(trace)", 133: '{"token_units":str(lot), "micro_usdc":str(back)}',
    },
    "round49/predicates.py": {
        61: "(376,393) if strict else (305,322)", 78: "type(body) is not bytes",
        82: 'parse_float=env["_order_decimal"]', 83: 'parse_constant=env["_order_constant"]',
        90: "exec(fields, state)", 92: 'state["impact"] > 1', 95: 'env["_route"]',
        101: "raw, out, {})", 106: "raw, out, labels)", 107: 'return state["minimum"]',
    },
    "round55/disposition.py": {
        42: "len(s) <= 20", 48: "len(s) <= 64", 59: "leg[k] != p[k]",
        65: 'leg["route_ok"] is not True', 67: 'leg["status"] != "ok"',
        72: 'leg["requested_bps"] != 74', 75: "9926 * expected <= 10000 * minimum <= 10000 * expected",
        79: 'p["market_ms"] <= start <= end <= review', 80: "expiry is None or _positive(expiry) and expiry > review",
        91: 'p["principal"] != 500000', 93: 'p["veto"] != (not (p["rug"] and p["macro"]))',
        95: 'p["market_ok"] and p["migration"] and p["rug"]', 99: "review <= migration + 90000",
        106: "buy[1] != sale[0]", 112: 'b["received_ms"] <= s["requested_ms"] <= b["requested_ms"] + 12000',
        124: 'not p["strict_pair"]', 143: "len(raw) <= 8192", 153: "def examine(raw, receipt=None)",
        161: 'if not out["admissible"]', 164: '"provisional", "independent_confirmation_missing"',
        167: '(*sorted(LINK), "review_ms", "principal")', 168: 'buy_ms=p["buy"]["requested_ms"]',
        169: 'token_units=out["minimum_lot_raw"]', 171: "type(receipt[k]) is not type(v)",
        172: '"pair_incomplete", "independent_binding_mismatch"',
    },
}


def check():
    trees = {}
    for name, pin in PINS.items():
        data = (BASE / name).read_bytes()
        assert sha256(data).hexdigest() == pin
        lines = data.decode("utf8").splitlines()
        for line, key in ANCHORS[name].items():
            assert key in lines[line-1], (name, line)
        if name.endswith(".py"):
            trees[name] = ast.parse(data).body

    def fieldset(name, key):
        node, = [n for n in trees[name] if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == key]
        return ast.literal_eval(node.value)

    shadow, target = "round49/shadow.py", "round55/disposition.py"
    event = fieldset(shadow, "EVENT")
    candidate = fieldset(shadow, "PAIR")
    links = fieldset(target, "LINK")
    flags = fieldset(target, "FLAGS")
    assert links == {"observation", "asset", "pool"}
    assert not (candidate | event) & (flags | {"review_ms","migration_ms","market_ms","expires_ms","status"})
    assert event >= {"start_ms","end_ms","code","slip_bps","body"}
    assert candidate >= {"principal","tokens","back","complete"}
    examine, = [n for n in trees[target] if isinstance(n, ast.FunctionDef) and n.name == "examine"]
    update, = [n for n in ast.walk(examine) if isinstance(n, ast.Call) and ast.unparse(n.func) == "binding.update"]
    fields = links | {"review_ms", "principal"} | {kw.arg for kw in update.keywords}
    assert len(fields) == 9 and fields - links == {"principal", "review_ms", "buy_ms", "sale_ms",
                                                   "token_units", "micro_usdc"}
    return dict(source_pins=len(PINS), line_checks=sum(map(len, ANCHORS.values())),
                receipt_fields=len(fields), direct_minimum_fields=2,
                carry="Only token units and minimum return carry directly from the old summary. Recheck principal, exact sale input, expected amounts, signed impacts and routes from the closed pair.",
                threshold="Request 74 bps. The earlier responder limit is 75 bps. Preserve both. Each new minimum must cover at least 99.26% of expected output.",
                status="HTTP 200 alone cannot establish provider success. Preserve refusals. Missing explicit expiry means unknown. Null is allowed, any known expiry must follow review.",
                missing="Relative offsets support elapsed times only. No absolute market, migration, review or leg clocks, anonymous observation binding, original risk ballot or independently retained receipt.",
                disposition="At most provisional for a compatible body. The old seal checks content only. Reprojecting it cannot confirm origin. Missing receipt is provisional only after a structurally admissible packet. A mismatched receipt blocks the pair.",
                admissible=False, calls=0, official_credit=0, verified_trades=0, live_authority=False)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
