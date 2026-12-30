"""An identical rounded minimum does not identify the quoted output."""
from pathlib import Path
import json
import runpy


def check(run):
    good = refused = 0
    for program in ("legacy","new"):
        # At sale the natural input is 496250. An invented nominal of 496400
        # puts that side on the same rounding boundary as entry.
        for index,side,quantity,nominal in ((0,"entry",500000,500000),(1,"exit",496250,496400)):
            minimum = nominal - nominal*3//400
            assert minimum == (nominal-1) - (nominal-1)*3//400
            for variant in ("whole","whole_minus_one","outer_minus_one"):
                visits = []
                def change(current,body,alternate):
                    if current!=side:
                        return
                    visits.append(True)
                    assert int(body["inAmount"]) == quantity
                    actual = nominal-int(variant=="whole_minus_one")
                    response = alternate(qty=quantity,out=actual)
                    assert int(response["otherAmountThreshold"]) == minimum
                    body.clear()
                    body.update(response)
                    if variant=="outer_minus_one":
                        body["outAmount"] = str(nominal-1)
                        body["routePlan"][-1]["swapInfo"]["outAmount"] = str(nominal-1)
                case = (program,side,variant)
                try:
                    r = run(program=program,edit=change)
                except Exception as exc:
                    raise AssertionError((case,type(exc).__name__)) from None
                assert visits == [True] and r["source"]=="inert" and not r["authority"],case
                coherent = variant!="outer_minus_one"
                assert r["full"] is coherent,case
                count = 2 if coherent else index+1
                assert r["observed_inputs"] == [500000,496250][:count],case
                assert len(r["sent"])==count and r["checks"]==["entry","exit"][:count],case
                if coherent:
                    assert r["decoded"][index]==[nominal-int(variant=="whole_minus_one"),minimum],case
                    assert r["paired_raw"] == [500000,496250,minimum if index else 492529],case
                    good += 1
                else:
                    assert r["reason"]==side+" unsupported or inconsistent route preview",case
                    assert len(r["decoded"])==index and r["paired_raw"]==[None,None,None],case
                    refused += 1
    assert good==8 and refused==4
    return dict(tests=12,coherent=good,outer_only_refused=refused,
                inputs=[500000,496250],entry_nominals=[500000,499999],
                entry_minimum=496250,exit_nominals=[496400,496399],
                exit_minimum=492677,authority=False,network_calls=0)


if __name__=="__main__":
    lead = runpy.run_path(str(Path(__file__).resolve().parents[1]/"witness.py"))
    print(json.dumps(check(lead["run"]),sort_keys=True))
