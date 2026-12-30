"""Object-only JSON decoding controls. All amounts and identifiers are invented."""
from decimal import Decimal
import json

_BASE, _ASSET, _POOL = ("1" * 31 + digit for digit in "234")
_MODES = ("signed", "integer", "legacy", "null_optional", "fee_text", "fee_int", "fee_omitted")


def _quote(buy, mode):
    src, dst = (_BASE, _ASSET) if buy else (_ASSET, _BASE)
    requested, output = (500000, 1000000) if buy else (992600, 500000)
    fee = requested // 100 if mode.startswith("fee_") else 0
    info = dict(inputMint=src, outputMint=dst, ammKey=_POOL, label="Pump.fun Amm",
                inAmount=str(requested - fee), outAmount=str(output))
    hop = dict(swapInfo=info, bps=10000)
    q = dict(inputMint=src, outputMint=dst, inAmount=str(requested), outAmount=str(output),
             router="metis", swapMode="ExactIn", slippageBps=74, routePlan=[hop],
             otherAmountThreshold=str(output * 9926 // 10000))
    if mode != "legacy":
        q["priceImpact"] = "@signed@"
    if mode in ("legacy", "signed"):
        q["priceImpactPct"] = "-0.0025" if buy else "0.00125"
    if mode == "integer":
        q["priceImpact"] = -1 if buy else 1
        hop["percent"] = 100
    if mode == "null_optional":
        q.update(priceImpactPct=None, platformFee=None, feeMint=None)
        hop.update(percent=None, candidateSwaps=None)
    if fee:
        hop.update(percent="@percent@", candidateSwaps=[])
        platform = dict(feeBps=100)
        if mode != "fee_omitted":
            platform.update(amount=fee if mode == "fee_int" else str(fee), feeMint=src)
        q.update(feeBps=100, feeMint=src, platformFee=platform)
    return q


def _wire(q, buy=True, spaced=False):
    options = dict(indent=2) if spaced else dict(separators=(",", ":"))
    text = json.dumps(q, allow_nan=False, **options)
    text = text.replace('"@signed@"', "-0.2500" if buy else "0.12500")
    text = text.replace('"@percent@"', "100.00")
    return ((" \t\r\n" + text + "\n\t ") if spaced else text).encode("ascii")


def cases():
    for side, buy in (("buy", True), ("sale", False)):
        for mode in _MODES:
            q = _quote(buy, mode)
            yield f"{side}_{mode}_compact", _wire(q, buy), True, True
            yield f"{side}_{mode}_spaced", bytearray(_wire(q, buy, True)), True, True
    # These are decodable objects. Quote interpretation is a separate stage.
    buy = _quote(True, "signed")
    sale = _quote(False, "integer")
    for label, record in (
        ("empty", {}), ("nested_pair", {"buy": buy, "sale": sale}),
        ("route_missing", {k: v for k, v in buy.items() if k != "routePlan"}),
        ("route_object", dict(buy, routePlan=buy["routePlan"][0])),
        ("amount_number", dict(buy, inAmount=500000)),
        ("null_primary", dict(buy, priceImpact=None)),
        ("null_fee_amount", dict(buy, platformFee={"feeBps": 0, "amount": None})),
    ):
        yield "object_" + label, _wire(record), True, True
    for label, root in (
        ("null", None), ("true", True), ("false", False), ("integer", 500000),
        ("decimal", -0.25), ("text_amount", "500000"), ("text_quote", _wire(buy).decode("ascii")),
        ("empty_list", []), ("quote_list", [buy]), ("pair_list", [buy, sale]),
    ):
        yield "root_" + label, _wire(root), False, False


def _typed(value):
    if type(value) is dict:
        return ("dict", tuple((k, _typed(v)) for k, v in value.items()))
    if type(value) is list:
        return ("list", tuple(map(_typed, value)))
    return type(value), value.as_tuple() if type(value) is Decimal else value


if __name__ == "__main__":
    assert __debug__
    rows = list(cases())
    assert len(rows) == len({r[0] for r in rows}) == len({bytes(r[1]) for r in rows}) == 45
    values = {}
    for key, body, old, new in rows:
        parsed = json.loads(body, parse_float=Decimal)
        assert (type(parsed) is dict) == old == new
        values[key] = parsed
    for mode in _MODES:
        buy, sale = (values[f"{side}_{mode}_compact"] for side in ("buy", "sale"))
        assert buy["otherAmountThreshold"] == sale["inAmount"] == "992600"
        for side, q in (("buy", buy), ("sale", sale)):
            assert _typed(q) == _typed(values[f"{side}_{mode}_spaced"])
            hop = q["routePlan"][0]
            info = hop["swapInfo"]
            assert all(type(q[k]) is str for k in ("inAmount", "outAmount", "otherAmountThreshold"))
            assert info["outAmount"] == q["outAmount"] and type(hop["bps"]) is int
            assert int(info["inAmount"]) + int(q["inAmount"]) * q.get("feeBps", 0) // 10000 == int(q["inAmount"])
            assert 10000 * int(q["otherAmountThreshold"]) == 9926 * int(q["outAmount"])
            if mode == "integer":
                assert type(q["priceImpact"]) is int
            elif mode == "legacy":
                assert "priceImpact" not in q and type(q["priceImpactPct"]) is str
            else:
                exact = Decimal("-0.2500" if side == "buy" else "0.12500")
                assert q["priceImpact"].as_tuple() == exact.as_tuple()
            if mode.startswith("fee_"):
                assert hop["percent"].as_tuple() == Decimal("100.00").as_tuple()
                fee = q["platformFee"]
                if mode == "fee_omitted":
                    assert "amount" not in fee and "feeMint" not in fee
                else:
                    assert type(fee["amount"]) is (int if mode == "fee_int" else str)
                    assert int(fee["amount"]) == int(q["inAmount"]) // 100
    print("45 cases passed: 28 full quote objects, 7 schema controls, 10 rejected roots")
