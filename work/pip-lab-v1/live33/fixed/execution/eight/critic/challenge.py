"""Client-free Order refusal checks. Only invented six-decimal flat-price inputs."""
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from types import SimpleNamespace


def check(route, candidate, probe):
    root = Path(__file__).resolve().parents[3]
    for path, digest in (
        ("routing/control/dispatcher.py",
         "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9"),
        ("operator/trial03/data/entry_quotes.py",
         "08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107"),
    ):
        assert sha256((root / path).read_bytes()).hexdigest() == digest
    r = SimpleNamespace(**route) if isinstance(route, dict) else route
    c = candidate
    assert r._SLIP == 74 and r.MAX_SLIPPAGE_PCT == 1
    assert c.quote_mint == r.USDC and c.price == 1 and c.mint_decimals == 6
    counts = Counter()
    keys = ("detail", "impact_source", "sign", "band")
    unknown = ("unknown",) * 4
    absent = object()

    def inspect(exc, side, coarse):
        out = probe(exc, side=side, coarse=coarse)
        assert type(out) is dict and set(out) == set(keys)
        return tuple(out[key] for key in keys)

    def reject_unknown(exc, side, coarse):
        assert inspect(exc, side, coarse) == unknown, ("unsafe explanation", side, coarse)
        counts["unknown_controls"] += 1

    # A primary magnitude alone cannot identify either side. Keep direct helper
    # calls and incomplete mirror checks distinct from a complete parser call.
    for helper, levels in (
        (r._impact, {"priceImpact": Decimal("-1.00000000000000000001")}),
        (r._match_impacts, {"priceImpact": Decimal("-2"), "priceImpactPct": "0.0001"}),
    ):
        for labels in ({}, {"inputMint": r.USDC}, {"outputMint": r.USDC},
                       {"inputMint": r.USDC, "outputMint": r.USDC},
                       {"inputMint": r.USDC, "outputMint": ""},
                       {"inputMint": None, "outputMint": r.USDC},
                       {"inputMint": r.USDC, "outputMint": " "},
                       {"inputMint": "\t", "outputMint": r.USDC}):
            try:
                helper(levels | labels)
            except r.Unavailable as exc:
                reject_unknown(exc, "entry", "entry_impact")
                reject_unknown(exc, "sale", "exit_impact")
            else:
                raise AssertionError("Refusal predicate did not run")

    # Intentional violation of the immediate-capture assumption. A fresh
    # post-mutation observation cannot authenticate the body as it used to be.
    changed = dict(inputMint=r.USDC, outputMint=c.mint, priceImpact=Decimal("-2"),
                   priceImpactPct="0.0001")
    try:
        r._match_impacts(changed)
    except r.Unavailable as exc:
        saved = probe.first()
        saved.note(exc, side="entry")
        original = saved.result("entry_impact")
        assert tuple(original[k] for k in keys) == (
            "dual_impact_limit", "priceImpact", "negative", "gt1_le2")
        changed["priceImpact"] = Decimal("2.00000000000000000001")
        assert inspect(exc, "entry", "entry_impact") == (
            "dual_impact_limit", "priceImpact", "positive", "gt2_le5")
        saved.note(exc, side="entry")
        assert saved.result("entry_impact") == original
        missing = probe.first()
        missing.note(ValueError("not a parser refusal"), side="entry")
        missing.note(exc, side="entry")
        assert tuple(missing.result("entry_impact")[k] for k in keys) == unknown
        for unsupported in (None, True, 0, b"entry_impact", "entry_impact ", ""):
            reject_unknown(exc, "entry", unsupported)
        reject_unknown(exc, "sale", "exit_impact")
    else:
        raise AssertionError("Missing mirror refusal")

    for lot, reverse, back in ((400000, 397040, 394102), (600000, 595560, 591153)):
        assert lot * 9926 == reverse * 10000
        assert (back - 1) * 10000 < reverse * 9926 < back * 10000
        for side in ("entry", "sale"):
            entry = side == "entry"
            prefix = "entry_" if entry else "exit_"
            src, dst = (r.USDC, c.mint) if entry else (c.mint, r.USDC)
            raw, minimum = (lot, reverse) if entry else (reverse, back)
            opposite = "sale" if entry else "entry"
            other = "exit_" if entry else "entry_"

            def run(primary=absent, legacy=absent, *, bad_pool=False, delta=0,
                    expected=None, category=None, detail=None, source="unknown",
                    sign="unknown", band="unknown", wrong_label=False, repeat=False):
                info = dict(ammKey=c.pair, label="Pump.fun Amm", inputMint=src,
                            outputMint=dst, inAmount=str(raw), outAmount=str(raw))
                if bad_pool:
                    info["ammKey"] = next("1" * 31 + digit for digit in "789"
                                          if "1" * 31 + digit not in {c.mint, c.pair, r.USDC})
                if wrong_label:
                    info["label"] = "Raydium"
                plan = [dict(bps=10000, swapInfo=info)]
                if repeat:
                    info["inAmount"] = info["outAmount"] = str(raw // 2)
                    plan[0]["bps"] = 5000
                    plan.append(deepcopy(plan[0]))
                data = dict(inputMint=src, outputMint=dst, inAmount=str(raw),
                            outAmount=str(raw), otherAmountThreshold=str(minimum + delta),
                            slippageBps=74, swapMode="ExactIn", router="metis", routePlan=plan)
                if primary is not absent:
                    data["priceImpact"] = primary
                if legacy is not absent:
                    data["priceImpactPct"] = legacy
                before = deepcopy(data)
                stage = "measure"
                try:
                    measured, magnitude = r._order_measure(c, data, src, dst, raw)
                    assert measured == minimum + delta
                    stage = "mirrors"
                    r._match_impacts(data)
                except r.Unavailable as exc:
                    assert stage == expected, (lot, side, stage, expected, detail)
                    if category is None:
                        assert str(exc) == "invalid slippage threshold"
                        assert inspect(exc, side, prefix + "slippage") == (
                            "minimum_out_of_bounds", "unknown", "unknown", "unknown")
                        reject_unknown(exc, side, prefix + "impact")
                        counts["threshold_precedence"] += 1
                    else:
                        coarse = prefix + category
                        observed = inspect(exc, side, coarse)
                        assert observed[0] == detail, (lot, side, detail, observed[0])
                        assert observed[1] == source, (lot, side, detail, source, observed[1])
                        assert observed[2:] == (sign, band), (lot, side, detail, sign, band, observed[2:])
                        assert inspect(exc, side, coarse) == observed
                        counts[detail] += 1
                        reject_unknown(exc, opposite, coarse)
                        reject_unknown(exc, opposite, other + category)
                        reject_unknown(exc, side, other + category)
                        reject_unknown(exc, side, coarse + "_extra")
                        reject_unknown(exc, side, prefix + ("wrong_pool" if category == "impact" else "impact"))
                        reject_unknown(r.Unavailable(str(exc)), side, coarse)
                        reject_unknown(ValueError(str(exc)), side, coarse)
                else:
                    assert expected is None and magnitude <= 1, (lot, side, expected, detail)
                    counts["parser_controls"] += 1
                assert data == before

            # Ceil-1 can be within one atom only for the fractional reverse.
            run(Decimal("-1.0"))
            run(legacy="1e-2")
            run(Decimal("1.0"), "-0.01")
            if not entry:
                run(Decimal("-0.3"), delta=-1)
            for delta in ((-1, 1) if entry else (-2, 1)):
                run(None, "0.0005", delta=delta, bad_pool=True, expected="measure")

            def held(primary=absent, legacy=absent, *, stage="measure", why="impact_invalid"):
                run(primary, legacy, bad_pool=stage == "measure", expected=stage,
                    category="impact_unknown", detail=why)

            held(why="impact_absent")
            held(None, "0.001")
            held(False, "0.001")
            held("1.01", "0.001")
            held(Decimal("100.00000000000000000001"))
            held(legacy=" .01", why="legacy_invalid")
            held(Decimal("-1.1"), "+0.001", stage="mirrors", why="legacy_invalid")
            held(Decimal("-0.25"), "0.00250000000000000000001", stage="mirrors",
                 why="impact_fields_disagree")

            for change, detail in (({"bad_pool": True}, "pool_key_mismatch"),
                                   ({"wrong_label": True}, "venue_label_mismatch"),
                                   ({"repeat": True}, "second_audited_portion")):
                run(Decimal("-1.01"), "bad", expected="measure", category="wrong_pool",
                    detail=detail, **change)

            # A tiny excess that collapses to float(1) is refused before route.
            run(Decimal("-1.00000000000000000001"), "0.002", bad_pool=True,
                expected="measure", category="impact", detail="exact_decimal_limit",
                source="priceImpact", sign="negative", band="gt1_le2")
            run(legacy="1.00000000000000000001e-2", bad_pool=True, expected="measure",
                category="impact", detail="exact_decimal_limit", source="priceImpactPct",
                sign="positive", band="gt1_le2")
            run(Decimal("0.25"), "-1.00000000000000000001e-2", expected="mirrors",
                category="impact", detail="exact_decimal_limit", source="priceImpactPct",
                sign="negative", band="gt1_le2")

            # Exact bands cannot be recovered from rounded exception text or floats.
            for value, band in (("2", "gt1_le2"), ("2.00000000000000000001", "gt2_le5"),
                                ("5", "gt2_le5"), ("5.00000000000000000001", "gt5_le10"),
                                ("10", "gt5_le10"), ("10.00000000000000000001", "gt10_le100"),
                                ("100", "gt10_le100")):
                run(Decimal("-" + value), "0.0001", expected="mirrors", category="impact",
                    detail="dual_impact_limit", source="priceImpact", sign="negative", band=band)
            run(Decimal("0.125"), "0.0200000000000000000001", expected="mirrors",
                category="impact", detail="dual_impact_limit", source="priceImpactPct",
                sign="positive", band="gt2_le5")
            run(Decimal("3"), "-0.03", expected="mirrors", category="impact",
                detail="dual_impact_limit", source="both", sign="mixed", band="gt2_le5")
            run(Decimal("-2"), "-0.0200000000000000000001", expected="mirrors",
                category="impact", detail="dual_impact_limit", source="both",
                sign="negative", band="unknown")
    return {"parser_cases": sum(v for k, v in counts.items() if k != "unknown_controls"),
            "counts": dict(counts), "requests": 0, "explanation_only": True,
            "first_snapshot_stable": True, "deferred_sign_and_band_changed": True,
            "unknown_first_stays_unknown": True}
