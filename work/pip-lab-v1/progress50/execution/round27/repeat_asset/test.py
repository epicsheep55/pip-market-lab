"""Offline tests. Every identity, timestamp and fee is invented."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


check = run_path(str(Path(__file__).with_name("rule.py")))["check"]
expected = dict(source_ref="c" * 64, source="https://api.jup.ag/swap/v2/order",
                venue="pumpswap", mint="toy", pool="pool", quote_mint="quote",
                token_program="program", at=102, buy_at=100, buy_received_at=100.5,
                sale_at=101, sale_received_at=101.5, cash_unit="micro_usdc",
                lot_unit="token_raw", principal=500000, lot=1, sale_minimum=497000)
fees = dict(network=100, priority=5, setup=0, other=0)
terms = dict(principal=500000, entry_fees=fees.copy(), rent=50,
             sale_minimum=497000, exit_fees=fees.copy())


def seal(data):
    data.pop("digest", None)
    encoded = json.JSONEncoder(sort_keys=True, separators=(",", ":")).encode(data)
    data["digest"] = sha256(encoded.encode("ascii")).hexdigest()
    return data


def fresh():
    return seal(dict(binding=dict(reversed(list(expected.items()))), terms=deepcopy(terms),
                     validated_at=102.25, expires_at=104))


accepted = rejected = 0


def test(review, ok=False, at=103, want=expected):
    global accepted, rejected
    result = check(want, review, at)
    assert type(result) is tuple and all(type(c) is str and c for c in result)
    assert (result == ()) == ok, (review, at, want, result)
    accepted += ok
    rejected += not ok


test(fresh(), True)
test(fresh(), True, 102.25)
test(fresh(), True, 103.999999999)
test(seal(dict(fresh(), validated_at=102)), True)
test(seal(dict(fresh(), validated_at=103)), True)
test(fresh(), False, 104)
test(fresh(), False, 105)
for value in (None, True, False, "103", 0, -1, float("inf"), float("nan")):
    test(fresh(), at=value)
    for key in ("validated_at", "expires_at"):
        test(seal(dict(fresh(), **{key: value})))
for value in (101.5, 101.999999999, 103.000000001):
    test(seal(dict(fresh(), validated_at=value)))
for key in fresh():
    r = fresh()
    del r[key]
    test(r)
for key, value in expected.items():
    r = fresh()
    del r["binding"][key]
    test(seal(r))
    r = fresh()
    r["binding"][key] = value + ("!" if type(value) is str else 1)
    test(seal(r))
    if type(value) is int:
        r = fresh()
        r["binding"][key] = float(value)
        test(seal(r))
for key in terms:
    r = fresh()
    del r["terms"][key]
    test(seal(r))
for key in ("principal", "sale_minimum"):
    for value in (True, float(terms[key]), terms[key] + 1, str(terms[key])):
        r = fresh()
        r["terms"][key] = value
        test(seal(r))
for key, value in (("lot", True), ("at", 101), ("sale_at", 100.25),
                   ("sale_received_at", 102.000001), ("buy_received_at", 99)):
    r = fresh()
    r["binding"][key] = value
    test(seal(r), want=dict(r["binding"]))
r = fresh()
r["binding"]["lot"] = True
test(seal(r))
for r in (None, {}, [], True, dict(fresh(), digest="0" * 64), seal(dict(fresh(), extra=1))):
    test(r)
for key in ("binding", "terms"):
    r = fresh()
    r[key]["extra"] = 1
    test(seal(r))
for key in ("validated_at", "expires_at"):
    r = fresh()
    r[key] += 0.25
    test(r)
r = fresh()
r["terms"]["entry_fees"]["network"] += 1
test(r)
test(seal(r), True)  # A new digest cannot authenticate an independently changed fee.
r = fresh()
r["binding"]["source_ref"] = "d" * 64
test(r, want=dict(r["binding"]))  # The stale digest must also cover the binding itself.
r = fresh()
r["terms"]["entry_fees"]["network"] = float("nan")
test(r)
r = fresh()
r["terms"]["entry_fees"]["network"] = r
test(r)
print(f"{accepted} accepted, {rejected} withheld, {accepted + rejected} cases verified")
