"""Invented clock-only cases. No market files are opened by compare()."""
from pathlib import Path
import runpy


def test():
    lib = runpy.run_path(str(Path(__file__).with_name("check.py")))
    ns, stamp, compare = (lib[k] for k in ("ns","stamp","compare"))
    second = 10**9
    a = ns("2026-12-30T17:38:10Z")
    assert stamp(a+1)=="2026-12-30T17:38:10.000000001Z"
    def packet(t,age):
        quotes = {} if age is None else {"AAPL":{"t":stamp(t-age)}}
        return dict(quote_seen=stamp(t),symbols=list(lib["SYMBOLS"]),quote_page={"quotes":quotes})
    tests = [
        (900*second,0,0,[]),
        (900*second,30*second,30*second,[]),
        (900*second,0,1,["source_gap"]),
        (900*second-1,1,0,["receipt_gap"]),
        (900*second,30*second+1,0,["entry_over_30s"]),
        (935*second,0,30*second+1,["exit_over_30s"]),
        (900*second,0,-1,["exit_future"]),
        (900*second,0,None,["exit_missing_source","unknown_source_gap"]),
        (0,0,0,["receipt_gap","source_gap"]),
    ]
    for elapsed,x,y,why in tests:
        r = compare(packet(a,x),packet(a+elapsed,y))
        first = r["rows"][0]
        assert first["blockers"]==why and first["v2_utc_only"]==(not why)
        assert r["v2_utc_only"]==int(not why) and r["supported"]==r["tighter"]==0
        if elapsed==900*second-1:
            assert r["paper_exit_window"] and r["paper_receipts_13_to_17"]
    return len(tests)


if __name__=="__main__":
    print(test(),"synthetic time checks passed")
