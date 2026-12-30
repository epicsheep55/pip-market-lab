"""Reproduce the market-only diagnostic with local files, without importing a reader."""
from pathlib import Path
from runpy import run_path
import json
import re

HERE=Path(__file__).resolve().parent
C=run_path(str(HERE/"compare.py"))
PAPER=C["PAPER"]
pin=C["digest"]
load=C["load"]


def component(name):
    return run_path(str(HERE/name))


def exact(obj):
    return json.dumps(obj,allow_nan=False,sort_keys=True,separators=(",",":"))


def preflight():
    if not __debug__:
        raise RuntimeError("Assertions required")
    env,freeze,entry,first,picks=C["schema"]()
    assert not {"paper_only","read_privately","once","_read","parse_news","HOST","http","ssl","sys"} & env.keys()
    assert set(k for k in env if not k.startswith("_"))=={
        "dt","D","re","count_ns","stamp","clock_check","regular_clock","value","parse_quotes",
        "PRIMARY","REVIEW_ONLY","TAPES","SYMBOLS","SECOND","MAX_AGE","STAMP"}
    pre=C["group"](first,env)
    times=component("residual/check.py")["check"]()
    assert times==load(HERE/"residual/EntryTimes.json")
    assert times["entry_age_counts"]=={"5":7,"10":10,"30":10,"90":11}
    assert pre["within_30s"]==10 and pre["filtered"]==11 and pre["xnas"]==18
    assert pre["requested"]==pre["received"]==21
    assert picks=={"all":"AAPL","tagged":"AAPL"}
    assert component("residual/test.py")["test"]()==9
    independent=component("critic/check.py")["check"]()
    assert exact(independent)==exact(load(HERE/"critic/Check.json"))
    # Negative controls stop before any quote parsing. The only real receipt at
    # this stage is the pinned entry. No price or fabricated exit is used.
    mutations=[("unavailable","test"),("orders",True),("is_open",False),("feed","other"),
               ("monotonic_ns",1),("in_window",False),("symbols",[]),("quote_rules_sha256","test"),
               ("mode","other"),("quote_seen","2026-12-30T17:40:00.000000000Z")]
    for k,v in mutations:
        try:
            C["filtered"]({**entry,k:v},"entry",env,freeze)
        except ValueError:
            continue
        raise AssertionError("accepted inconsistent header "+k)
    return dict(entry=pre,choices=picks,distinct_symbols=1,threshold_utc=times["receipt_900_utc"],
                clock_tests=9,rejected_headers=len(mutations),monotonic=False,orders=0)


def outcome(source):
    # Loading a second packet is possible only through an explicit release digest.
    assert set(source)=={"exit_sha256"} and re.fullmatch(r"[a-f0-9]{64}",source["exit_sha256"])
    ex=load(PAPER/"Exit.json",source["exit_sha256"])
    if "unavailable" in ex or not ex.get("in_window"):
        return dict(phase="exit unavailable or outside window",report=None,checks=None,orders=0)
    result,times,audit=C["evaluate"](ex)
    compare=result["comparison"]
    outputs=compare["rows"]
    assert times["receipt_gap_ns"]==compare["receipt_gap_ns"]
    assert all(times[k] for k in ("paper_entry_window","paper_exit_window","paper_receipts_13_to_17"))
    assert times["supported"]==times["tighter"]==audit["supported"]==audit["tighter"]==0
    assert times["monotonic_evidence"] is False and compare["monotonic_gap_ns"] is None
    assert len(times["rows"])==len(outputs)==18
    for row,time in zip(outputs,times["rows"],strict=True):
        assert row["symbol"]==time["symbol"]
        if row["matched"]:
            assert row["age_ns"]==[time["entry_age_ns"],time["exit_age_ns"]]
            assert row["source_gap_ns"]==time["source_gap_ns"]
        assert row["descriptive"]==(row["matched"] and time["v2_utc_only"])
        if row["descriptive"]:
            assert row["reasons"]==["monotonic_unavailable"]
        else:
            assert row["net"] is row["stress_net"] is None
    assert not any(row["eligible"] or row["supported"] for row in outputs)
    rows={r["symbol"]:r for r in outputs}
    chosen={}
    for sym in sorted(set(result["choices"].values())-{None}):
        item=rows[sym]
        chosen[sym]=dict(labels=sorted(k for k,v in result["choices"].items() if v==sym),
                         descriptive=item["descriptive"],supported=False,
                         one_share_ticket_usd="1",modeled_round_trip_tickets_usd="2",
                         price_change=item["price_change"],fee_total=item["fees"],base_net=item["net"],
                         stress_net=item["stress_net"],reasons=item["reasons"])
    assert len(chosen)==result["unchanged_choices"]
    result["choices_once"]=chosen
    match=compare["summary"]["matched"]
    gaps=dict(matched=match,
              receipt_gap_ok=times["receipt_gap_ok"],
              matched_with_age_30s=sum(r["matched"] and max(r["age_ns"])<=30*10**9 for r in outputs),
              matched_with_source_900s=sum(r["matched"] and r["source_gap_ns"]>=900*10**9 for r in outputs),
              matched_with_both_age_and_source=sum(r["matched"] and max(r["age_ns"])<=30*10**9 and
                                                     r["source_gap_ns"]>=900*10**9 for r in outputs))
    assert compare["summary"]["descriptive"]==(gaps["matched_with_both_age_and_source"] if times["receipt_gap_ok"] else 0)
    return dict(phase="released",report=result,orders=0,checks=dict(matched_checks=gaps,
                independent_audit=audit,independent_utc_descriptive=times["v2_utc_only"]))


def check():
    pre=preflight()
    assert exact(pre)==exact(load(HERE/"Preflight.json"))
    ready=load(HERE/"Ready.json")
    assert ready["after_entry_before_exit"] is True
    for name,checksum in ready["files"].items():
        item=HERE/name
        assert item.resolve().is_relative_to(HERE) and pin(item)==checksum,name
    release=HERE/"Source.json"
    if not release.exists():
        return {"stage":"entry only","preflight":pre}
    report=outcome(load(release))
    assert exact(report)==exact(load(HERE/"Observation.json"))
    records=load(HERE/"Release.json")
    for filename,checksum in records["files"].items():
        p=HERE/filename
        assert p.resolve().is_relative_to(HERE) and pin(p)==checksum,filename
    assert records["orders"]==0 and records["internal_only"] is True
    for page in HERE.rglob("*.md"):
        for link in re.findall(r"\]\(([^)]+)\)",page.read_text(encoding="utf8")):
            if not link.startswith("https://"):
                assert (page.parent/link.split("#")[0]).exists(),link
    return dict(stage=report["phase"],summary=report["checks"],orders=0)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
