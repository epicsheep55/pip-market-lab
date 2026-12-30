"""Test the decoder boundary with opaque fields from the lead's inert fixture only."""
from collections import Counter


def check(run):
    counts = Counter()
    for program in ("legacy","new"):
        baseline = run(program=program)
        assert baseline["source"] == "inert" and baseline["full"] is True
        assert baseline["checks"] == ["entry","exit"]
        assert baseline["observed_inputs"] == [500000,496250]
        assert baseline["decoded"][0] == [500000,496250]
        assert len(baseline["sent"]) == len(baseline["decoded"]) == 2
        counts["baseline"] += 1

        for index,target in enumerate(("entry","exit")):
            for variant in ("identical","outer_minus_one","missing","owner","program",
                            "inner_input","inner_output","bad_minimum"):
                changed = []

                def edit(side,body,alternate):
                    if side != target:
                        return
                    changed.append(True)
                    raw = int(body["inAmount"])
                    nominal = int(body["outAmount"])
                    assert raw == (500000,496250)[index]
                    assert int(body["otherAmountThreshold"]) == nominal-nominal*3//400
                    if variant=="outer_minus_one":
                        # Rewrite the complete public output chain. At entry this
                        # changes the nominal amount but leaves the minimum equal.
                        out = nominal-1
                        body["outAmount"] = str(out)
                        body["routePlan"][-1]["swapInfo"]["outAmount"] = str(out)
                        minimum = out-out*3//400
                        assert index or minimum == 496250 == int(body["otherAmountThreshold"])
                        body["otherAmountThreshold"] = str(minimum)
                    elif variant=="bad_minimum":
                        body["otherAmountThreshold"] = str(int(body["otherAmountThreshold"])-1)
                    elif variant=="missing":
                        body.pop("swapInstruction")
                    else:
                        replacement = {
                            "identical":{},
                            "owner":{"point":"B"},
                            "program":{"program":"new" if program=="legacy" else "legacy"},
                            "inner_input":{"qty":500000 if index else raw+1},
                            "inner_output":{"out":nominal-1},
                        }[variant]
                        # Never inspect, decode, log or edit the opaque field.
                        body["swapInstruction"] = alternate(**replacement)["swapInstruction"]

                name = (program,target,variant)
                try:
                    result = run(program=program,edit=edit)
                except Exception as exc:
                    raise AssertionError((name,type(exc).__name__)) from None
                assert changed == [True] and result["source"] == "inert",name
                keep = variant=="identical"
                assert result["full"] is keep,name
                n = 2 if keep else index+1
                assert result["observed_inputs"] == [500000,496250][:n],name
                assert result["checks"] == ["entry","exit"][:n],name
                assert len(result["sent"]) == n,name
                assert result["decoded"] == baseline["decoded"][:2 if keep else index],name
                if keep:
                    assert result["reason"] == "verified",name
                else:
                    assert result["reason"] == target+" unsupported or inconsistent route preview",name
                counts[variant] += 1
    assert sum(counts.values()) == 34
    return dict(tests=34,controls=6,refusals=28,decoder_specific_refusals=24,
                by_variant=dict(counts),authority=False,network_calls=0,
                limit="Only inert public fixtures. No provider compatibility or price inferred.")
