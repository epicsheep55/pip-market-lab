"""Closed quote, clock and size evidence only. No transport, account or news logic."""
from decimal import Decimal as D
from fractions import Fraction as F
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
OPEN=HERE.parent/"opening"
OP=HERE.parents[2]/"operator"/"paper"
EXIT="a94c20ba2455fbcea1c0f61c93f4fa26ff6723cd0d98c7d2202abd0670ecb0ee"
FIRST="3ed2cf2462d01bbb38fa48f3144b8d4838936b1ca56a6eb21e604cdc02a1ccd3"
RESULT="3c1339533eeea2fb0ff126e3afd314654cc0f82a2097b58e823db40b26b7141a"


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    opener=run_path(str(OPEN/"verify.py"))
    checked=opener["checked"]
    for root in (HERE,OPEN):
        for filename,digest in json.loads((root/"Seals.json").read_bytes()).items():
            assert (root/filename).resolve().is_relative_to(root)
            checked(root/filename,digest)
    first,reader=opener["opening"]()
    name=first["summary"]["minimum_spread"]
    assert name=="AAPL"
    initial=first["rows"][name]
    q=reader["decode"](checked(OP/"Exit.json",EXIT))["quote_page"]["quotes"]
    locked=json.loads(checked(HERE/"Independent.json",FIRST))
    assert locked["as_read"]=="2026-12-30T17:53:48+00:00"
    summary,exit=reader["read_sealed"]("exit")
    assert summary==locked["summary"] and summary["packet_sha256"]==EXIT
    assert summary["observed_utc"]=="2026-12-30T17:53:06.283775400Z"
    assert summary["spread_order"]==["NVDA","AAPL","GOOG","AMZN","GOOGL"]
    assert summary["counts"]=={"pass":5,"old":6,"too old for paper":4,
                                "spread over 25 bps":3,"instrument under review":3}
    assert set(q)==set(exit["rows"])==set(locked["rows"])
    for symbol,row in exit["rows"].items():
        raw=q[symbol]
        assert row|dict(ap=str(raw["ap"]),bp=str(raw["bp"]))==locked["rows"][symbol]
        assert raw["ax"]==raw["bx"]=="V" and raw["c"]==["R"]
        assert raw["z"]=={"TEVA":"A","SPY":"B","VNQ":"B"}.get(symbol,"C")
    last=locked["rows"][name]
    assert last["bp"]=="338.76" and last["ap"]=="338.86" and initial["ap"]=="340.06"
    assert F(last["spread_bps_exact"])==F(100000,33881) and last["age_ns"]==1383941128
    assert initial["ask_units"]==last["bid_units"]==40
    planned=min(3_900_000_000//F(initial["ap"]),10**6*initial["ask_units"])
    assert planned==11_468_564
    ns=reader["ns"]
    delta=ns(exit["receipt_utc"])-ns(first["summary"]["observed_utc"])
    update=ns(last["source_utc"])-ns(initial["source_utc"])
    _,entry=reader["read_sealed"]("entry")
    outcome=reader["fixed_sale"](entry,exit,name,planned)
    assert outcome=="both_quote_checks_pass"
    assert locked["opening_choice"]==dict(symbol=name,quantity_microshares=planned,status=outcome,
                                          receipt_gap_ns=delta,source_gap_ns=update)
    other=run_path(str(HERE/"critic/check.py"))["run"]()
    assert other["sha256"]==EXIT and other["entry_sha256"]==opener["ENTRY"]
    assert other["receipt_gap_ns"]==delta==896_165_506_100
    assert other["aapl_source_gap_ns"]==update==896_175_074_291
    assert other["aapl_exit_age_ns"]==last["age_ns"] and other["aapl_entry_age_ns"]==initial["age_ns"]
    assert other["market_clock_age_ns"]==summary["provider_age_at_quote_ns"]==1_369_098_621
    assert other["order"]==summary["spread_order"] and other["counts"]==summary["counts"]
    assert other["eligibility"]=={k:v["status"] for k,v in exit["rows"].items()}
    sizes=run_path(str(HERE/"months/check.py"))["run"]()
    assert sizes["raw_sizes_checked"]==84 and sizes["symbol"]==name
    assert sizes["gross_bounds"]["3900"]==dict(microshares=planned,required_bid_units=12,
                                                bid_size_sufficient=True,one_unit_short_sufficient=False)
    small=F(sizes["exact_one_dollar_shares"])
    assert small==1/F(initial["ap"]) and sizes["baseline_8_blocked"]
    assert sizes["gross_bounds"]["1"]["microshares"]==2940 and not sizes["floored_one_meets_minimum"]
    assert F(2940,10**6)*F(initial["ap"])==F("0.9997764")
    # Compare the operator's all-stock case after the independent reconstruction.
    result=reader["decode"](checked(OP/"Result.json",RESULT))
    assert result["entry"]==entry["receipt_utc"] and result["exit"]==exit["receipt_utc"]
    assert result["duration_ns"]==delta and result["exit_sha256"]==EXIT
    assert result["selection_sha256"]==opener["SELECTION"] and result["picks"]["all"]==name
    assert result["exit_counts"]=={opener["REASONS"][key]:v for key,v in summary["counts"].items()}
    assert result["exit_passed"]==summary["spread_order"]
    cases=[r for r in result["rows"] if r["selection"]=="all"]
    assert len(cases)==6 and {(r["case"],r["per_side_bps"]) for r in cases}=={
        (c,x) for c in ("capped","large","one_dollar") for x in (5,20)}
    for row in cases:
        assert row["symbol"]==name and row["unpriced"] is False
        quantity=F(row["modeled_shares"])
        if row["case"]=="capped":
            assert quantity==0 and "minimum" in row["status"]
            continue
        assert row["status"]=="illustrative round trip"
        assert D(row["ask"])==D(initial["ap"]) and D(row["bid"])==D(last["bp"])
        assert quantity<=min(initial["ask_units"],last["bid_units"])
        if row["case"]=="large":
            assert quantity==F(planned,10**6)
        else:
            assert abs(quantity-small)<F(1,10**46)
    assert result["research_only"] is True and type(result["orders"]) is int and result["orders"]==0
    return dict(research_only=True,orders=0,receipt_gap_ns=delta,exit_order=summary["spread_order"],
                symbol=name,selected_ask=initial["ap"],selected_bid=last["bp"],
                quote_tests=outcome,large_microshares=planned,exit_bid_units=last["bid_units"],
                observed_executions=0,actual_fractional_availability=None)


if __name__=="__main__":
    def offline(event,args):
        if event.startswith(("socket.","subprocess.")) or event=="os.system":
            raise RuntimeError("offline only")
    sys.addaudithook(offline)
    print(json.dumps(run(),sort_keys=True))
