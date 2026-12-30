"""Synthetic flat-price Order bodies. Never a dispatch, fill, price observation or authority."""
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path


# Independent oracle for the ceiling convention in routing/eight/witness.py.
# The inner parser also permits floor when the product has a fractional unit.
LOTS = {400_000: (397_040, 394_102), 600_000: (595_560, 591_153)}
CASES = (
    "ok", "input_minus_one", "input_plus_one", "route_input_minus_one",
    "route_output_plus_one", "minimum_minus_one", "minimum_plus_one",
    "minimum_minus_two", "wrong_pool", "wrong_asset", "bad_bps", "bad_router",
    "bad_mode", "missing_impact", "invalid_impact", "invalid_amount",
    "missing_route", "split", "bad_fee", "impact_over", "boolean_bps",
    "zero_amount", "oversize_amount", "numeric_amount",
)


def body(candidate, raw, side="entry", case="ok"):
    """raw always denotes the original USDC input, including for a sale body."""
    if type(raw) is not int or raw not in LOTS or side not in ("entry", "sale"):
        raise ValueError("expected a synthetic 40 or 60 cent entry or sale")
    if case not in CASES and not (case == "nominal_reverse" and side == "sale"):
        raise ValueError("unknown control")
    c = candidate
    if (c.price != 1 or c.mint_decimals != 6 or c.dex_id != "pumpswap"
            or len({c.mint, c.quote_mint, c.pair}) != 3):
        raise ValueError("expected the six-decimal flat PumpSwap fixture")
    first = (raw * 9926 + 9999) // 10_000
    src, dst, amount = ((c.quote_mint, c.mint, raw) if side == "entry" else
                        (c.mint, c.quote_mint, first))
    minimum = (amount * 9926 + 9999) // 10_000
    hop = dict(ammKey=c.pair, label="Pump.fun Amm", inputMint=src, outputMint=dst,
               inAmount=str(amount), outAmount=str(amount))
    step = dict(bps=10_000, percent=100, swapInfo=hop)
    data = dict(inputMint=src, outputMint=dst, inAmount=str(amount), outAmount=str(amount),
                router="metis", swapMode="ExactIn", slippageBps=74, feeBps=0,
                otherAmountThreshold=str(minimum), priceImpact=-.1, routePlan=[step])
    if case in ("input_minus_one", "input_plus_one", "nominal_reverse"):
        sent = {"input_minus_one": amount-1, "input_plus_one": amount+1,
                "nominal_reverse": raw}[case]
        data["inAmount"] = hop["inAmount"] = str(sent)
    elif case == "route_input_minus_one":
        hop["inAmount"] = str(amount-1)
    elif case == "route_output_plus_one":
        hop["outAmount"] = str(amount+1)
    elif case.startswith("minimum_"):
        delta = {"minimum_minus_one": -1, "minimum_plus_one": 1, "minimum_minus_two": -2}[case]
        data["otherAmountThreshold"] = str(minimum+delta)
    elif case == "wrong_pool":
        hop["ammKey"] = "1"*31 + "8"
        assert hop["ammKey"] != c.pair
    elif case == "wrong_asset":
        data["outputMint"] = c.pair
    elif case == "bad_bps":
        data["slippageBps"] = 76
    elif case == "boolean_bps":
        data["slippageBps"] = True
    elif case == "bad_router":
        data["router"] = "unsupported"
    elif case == "bad_mode":
        data["swapMode"] = "ExactOut"
    elif case == "missing_impact":
        del data["priceImpact"]
    elif case == "invalid_impact":
        data["priceImpact"] = "-0.1"
    elif case == "impact_over":
        data["priceImpact"] = -1.01
    elif case == "missing_route":
        del data["routePlan"]
    elif case == "split":
        step["bps"] = 10_001
    elif case == "bad_fee":
        data["feeBps"] = True
    elif case in ("invalid_amount", "zero_amount", "oversize_amount", "numeric_amount"):
        data["outAmount"] = {"invalid_amount": "0" + str(amount), "zero_amount": "0",
                             "oversize_amount": str(2**64), "numeric_amount": amount}[case]
    return data


def pair(candidate, raw):
    return body(candidate, raw), body(candidate, raw, "sale")


def check(candidate, measure):
    """Pass the native routing/control/dispatcher._order_measure, never its outer dispatch."""
    if not __debug__:
        raise RuntimeError("assertions required")
    root = Path(__file__).resolve().parents[3]
    module = measure.__globals__
    assert module["_order_measure"] is measure and candidate.quote_mint == module["USDC"]
    for fn, path, digest in (
        (measure, "routing/control/dispatcher.py",
         "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9"),
        (module["_route"], "operator/trial03/data/entry_quotes.py",
         "08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107"),
    ):
        source = root / path
        assert Path(fn.__code__.co_filename).resolve() == source
        assert sha256(source.read_bytes()).hexdigest() == digest
    params, unavailable = module["_order_params"], module["Unavailable"]
    positive = floor_ok = over = held = invalid = 0
    lots = []
    for raw, (tokens, returned) in LOTS.items():
        entry, sale = pair(candidate, raw)
        assert int(entry["otherAmountThreshold"]) == tokens == int(sale["inAmount"])
        assert int(sale["otherAmountThreshold"]) == returned
        for side, qty, minimum in (("entry", raw, tokens), ("sale", tokens, returned)):
            src, dst = ((candidate.quote_mint, candidate.mint) if side == "entry"
                        else (candidate.mint, candidate.quote_mint))
            requested = params(candidate, src, dst, qty)
            assert requested["slippageBps"] == "74" and requested["amount"] == str(qty)
            assert (requested["inputMint"], requested["outputMint"]) == (src, dst)
            for case in CASES + (("nominal_reverse",) if side == "sale" else ()):
                data = json.loads(json.dumps(body(candidate, raw, side, case)), parse_float=Decimal)
                floor = side == "sale" and case == "minimum_minus_one"
                try:
                    got, impact = measure(candidate, data, src, dst, qty)
                except unavailable:
                    assert case not in ("ok", "impact_over") and not floor
                    held += 1
                    continue
                assert case in ("ok", "impact_over") or floor, (raw, side, case)
                assert got == minimum - int(floor)
                if case == "impact_over":
                    # Only the outer reader tests this parsed magnitude against its cap.
                    assert impact == 1.01 and impact > module["MAX_SLIPPAGE_PCT"]
                    over += 1
                else:
                    assert impact == .1
                    floor_ok += int(floor)
                    positive += int(not floor)
        lots.append(dict(input_micro_usdc=raw, entry_min=tokens, sale_input=tokens,
                         sale_min_ceil=returned, sale_min_floor=returned-1))
    for raw in (False, None, 0, 399999, 400001, 500000, 599999, 600001, 400000., "600000"):
        try:
            pair(candidate, raw)
        except ValueError:
            invalid += 1
        else:
            raise AssertionError("wrong case admitted")
    assert positive == 4 and floor_ok == 2 and over == 4
    assert positive + floor_ok + over + held == 4*len(CASES) + 2
    return dict(authority=False, dispatches=0, requested_bps=74, reported_bps=74, lots=lots,
                positive_legs=positive, alternative_floor_legs=floor_ok, parsed_over_cap=over,
                parser_refusals=held, invalid_fixture_inputs=invalid)
