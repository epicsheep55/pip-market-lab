"""Synthetic evaluator contract. No collector code, external sources or packet reads.

Before amendment, quality.py SHA-256
0930f52ea463633f81c71e9047e597479a38a46288bf16d6efbf7462a86b3e21
raised ValueError('contradictory_completion') on 56 returned empty responses
with coverage='partial' and error='ExitError'. Preserve the error and all cells.
"""
from pathlib import Path
from types import FunctionType
import json
import runpy


def check():
    folder=Path(__file__).resolve().parent
    source=runpy.run_path(str(folder/"check.py"))
    q=runpy.run_path(str(folder.parent/"quality.py"))
    mapping=dict(zip(source["NAMES"],q["NAMES"],strict=True))
    def render(template):
        rows=[]
        for row in template["rows"]:
            synthetic=[]
            for i,state in enumerate(row["data"]):
                synthetic.append(dict(t="2026-12-30T17:40:0"+str(8-i)+"Z",
                                      z="C",c=["R"],bx="V",ax="V",bs=1,bp=1000,
                                      ap={"tight":1001,"wide":1004,"rejected":1000}[state],
                                      **{"as":1}))
            rows.append(dict(row,symbol=mapping.get(row["symbol"],row["symbol"]),
                             seen="2026-12-30T17:56:02Z",data=synthetic))
        packet=dict(template, rows=rows, symbols=[mapping[s] for s in template["symbols"]],
                    research_only=True,orders=0,endpoint="Alpaca Trading Paper",
                    start=q["LOW"],end=q["CUTOFF"],source_sha256=q["SOURCES"]["tape/pair.py"],
                    plan_sha256=q["SOURCES"]["tape/Plan.md"],
                    started="2026-12-30T17:56:01Z",ended="2026-12-30T17:56:05Z")
        if template["coverage"]=="partial":
            packet["error"]="ExitError" if len(rows)==56 else "Interrupted"
        return packet
    totals={"compared":0,"refused":0}
    def compare(template):
        packet=render(template)
        try:
            expected=source["audit"](template)
        except ValueError:
            try:
                q["evaluate"](packet)
            except ValueError:
                totals["refused"]+=1
                raise
            raise AssertionError("evaluator admitted invalid synthetic packet")
        actual=q["evaluate"](packet)
        assert actual["research_only"] is True and actual["orders"]==0 and actual["live_authority"] is False
        assert actual["request_state"]==packet["coverage"] and actual["failure"]==packet.get("error")
        assert actual["queries"]==expected["attempted"] and actual["returned"]==expected["returned"]
        group=actual["groups"]["all"]
        assert (group["symbols"],group["expected_slots"])==(28,56)
        assert (group["paired_present"],group["paired_valid"],group["paired_eligible"])==(
            expected["raw_pairs"],expected["comparable"],expected["both_tight"])
        assert (group["mean_sip_minus_iex_bps"] is None)==(expected["comparable"]==0)
        for f,counts in expected["feeds"].items():
            feed=group["by_feed"][f]
            translated={dict(unreturned="interrupted",rejected="invalid").get(k,k):v for k,v in counts.items()}
            assert {k:v for k,v in feed["states"].items() if v}==translated
            assert feed["denominator"]==28 and feed["returned"]==28-counts.get("unattempted",0)-counts.get("unreturned",0)
        totals["compared"]+=1
        return expected

    # Replay the frozen control generator against both implementations in a private namespace.
    tests=source["check"]
    replay=FunctionType(tests.__code__,dict(tests.__globals__,audit=compare))
    base=replay()
    assert totals["compared"]+totals["refused"]==base["checks"]==209
    for state,paired in (("missing",0),("tight",28)):
        result=compare(source["packet"]([state]*56))
        assert result["returned"]==56 and result["unreturned"]==0 and result["both_tight"]==paired
    return dict(original_cases=209,terminal_errors=2,**totals,total=sum(totals.values()),real_packets=0)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
