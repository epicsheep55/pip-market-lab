"""Independent fixed-pair challenges. Same inert Build seam as the lead."""
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent


def check():
    run = runpy.run_path(str(HERE.parent/"fixture.py"))["run"]
    probes = runpy.run_path(str(HERE/"audit.py"))
    unexpected = []
    def attempt(name,edit=None):
        try:
            return run(edit=edit)
        except Exception as exc:
            unexpected.append((name,type(exc).__name__))
            raise AssertionError(unexpected) from None

    def held(result,side):
        assert not result["authority"] and result["decoder_stub"] and not result["full"]
        assert result["observed_inputs"] == ([500000] if side=="entry" else [500000,496250])
        assert len(result["sent"]) == (1 if side=="entry" else 2)
        assert (result["entry"] is None) == (side=="entry")
        assert result["exit"] is None

    def move(row,amount,both=False):
        hop = row["routePlan"][0]["swapInfo"]
        row["outAmount"] = hop["outAmount"] = str(amount)
        row["otherAmountThreshold"] = str(amount-amount*3//400)
        if both:
            row["inAmount"] = hop["inAmount"] = str(amount)

    base = attempt("unchanged")
    assert base["full"] and base["observed_inputs"] == [500000,496250]
    assert base["entry"]["expected"] == 500000 and base["entry"]["minimum"] == 496250
    assert base["exit"]["expected"] == 496250 and base["exit"]["minimum"] == 492529
    assert not base["authority"] and base["decoder_stub"]

    # Change only the true buy output. The next request must follow its minimum.
    for out in (499999,500001):
        def adjust(side,row):
            if side=="entry":
                move(row,out)
        case = attempt(f"valid-output-{out}",adjust)
        assert case["full"] and case["observed_inputs"] == [500000,out-out*3//400]

    rewrites = 0
    for target,wrong in (("entry",499999),("entry",500001),("exit",496249),
                         ("exit",496251),("exit",500000)):
        for mode in ("top","hop","coherent"):
            def change(side,row):
                if side!=target:
                    return
                if mode=="top":
                    row["inAmount"] = str(wrong)
                elif mode=="hop":
                    row["routePlan"][0]["swapInfo"]["inAmount"] = str(wrong)
                else:
                    move(row,wrong,both=True)
            result = attempt(f"{target}-{mode}-{wrong}",change)
            held(result,target)
            suffix = "invalid route preview" if mode=="top" else "partial or inconsistent route"
            assert result["reason"] == target+" "+suffix
            rewrites += 1

    # A wrong pool fails the route check even if the ratio is over the cap.
    for target in ("entry","exit"):
        for impact in ("0.01","0.0101"):
            def substitute(side,row):
                if side==target:
                    row["routePlan"][0]["swapInfo"]["ammKey"] = "other-inert-pool"
                    row["priceImpactPct"] = impact
            result = attempt(f"{target}-wrong-pool-{impact}",substitute)
            held(result,target)
            assert result["reason"] == target+" route misses audited pool"

    # At an otherwise valid pool a bad threshold and an excessive impact have
    # different refusal priorities. Neither yields a pair or another endpoint.
    mixed = 0
    def tracked(edit):
        return attempt(f"mixed-{mixed}",edit)
    for target,over,result in probes["mixed_cases"](tracked):
        held(result,target)
        if over:
            assert "exceeds the 1% cap on "+target in result["reason"]
        else:
            assert result["reason"] == target+" unsupported or inconsistent route preview"
        mixed += 1
    assert mixed == 16 and rewrites == 15
    return dict(positive_controls=3,amount_refusals=rewrites,wrong_pool_refusals=4,
                mixed_cases=mixed,impact_precedes_decode=8,total=38,
                nominal_sale_substitution_held=True,false_floor_held=True,
                unexpected=unexpected,decoder_stub=True,authority=False,
                limit="Public guard checks only. No evidence of a decoded provider response.")


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
