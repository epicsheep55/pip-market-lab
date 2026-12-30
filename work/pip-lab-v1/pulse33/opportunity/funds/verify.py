"""Read only retained documentation, directory evidence and clock controls."""
from datetime import date, datetime
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]


def read(name):
    return json.loads((HERE/name).read_bytes())


def local(name):
    return run_path(str(HERE/name))


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    for name,digest in read("Seals.json").items():
        p=(HERE/name).resolve()
        assert p.is_relative_to(HERE) and sha256(p.read_bytes()).hexdigest()==digest, name
    owners=read("Owners.json")
    assert len(owners)==3 and {r["id"] for r in owners}=={"opportunity","months","critic"}
    assert len({r["task"] for r in owners})==len({r["file"] for r in owners})==3
    assert all((HERE/r["file"]).is_file() for r in owners)
    doc=read("Benchmarks.json")
    spy,vnq=doc["rows"]
    assert doc["requested_feed"]=="iex" and not doc["feed_entitlement_verified"]
    assert doc["quotes_collected"]==doc["orders"]==0 and doc["research_only"] is True
    assert [spy["symbol"],vnq["symbol"]]==["SPY","VNQ"]
    for row in (spy,vnq):
        assert row["country"]=="US" and row["tradable"] is False
        assert row["current_primary_venue"] is row["issuer_class_id"] is row["iex_eligibility"] is None
    s=local("months/verify.py")["run"]()
    assert spy["name"]==read("months/Source.json")["title"].replace("®","")
    assert spy["vehicle"]==s["legal_form"]=="unit_investment_trust"
    assert spy["document_date"]==s["as_of"] and spy["days_to_receipt"]==s["age_calendar_days"]==91
    assert spy["directory_cik"]=="0000884394" and spy["sec_directory_label"]=="NYSE"
    assert spy["source_exchange"] is s["primary_venue"] is None
    v=read(vnq["document"])
    assert v["url"]=="https://fund-docs.vanguard.com/FA0986.pdf"
    assert v["sha256"]=="0428c9f2882f4eae44d248278bc798f48fe8bace8a2e16d77c7fa870e9216058"
    assert v["status"]==200 and v["content_type"]=="application/pdf" and v["pages"]==2
    request,receipt=map(datetime.fromisoformat,(v["request_utc"],v["receipt_utc"]))
    assert receipt>=request and (receipt.date()-date.fromisoformat(vnq["document_date"])).days==2009
    assert vnq["days_to_receipt"]==2009 and vnq["source_exchange"]=="NYSE Arca"
    assert vnq["source_exchange_date"]==vnq["document_date"]=="2021-06-30"
    assert vnq["directory_cik"] is vnq["sec_directory_label"] is None
    assert vnq["name"]=="Vanguard Real Estate ETF"
    evidence=local("critic/evidence.py")["run"]()
    assert evidence["exact_tickers"]==["SPY"] and evidence["directory_arca_confirmations"]==0
    assert evidence["multiple_tickers"]==1418 and evidence["issuer_count"]==7930
    checks=local("critic/check.py")["run"]()
    assert checks["classified"]==473 and checks["states"]["same_regular_session"]==58
    assert checks["rejected"]==108 and checks["reasons"]==dict(malformed=72,time_order=36)
    clock=local("session.py")["classify"]
    calendar=run_path(str(LAB/"desks33/windows/windows.py"))["session_window"]
    turn=run_path(str(LAB/"world33/year_turn/sessions.py"))["session"]
    for day in ("2026-12-30","2026-12-31"):
        window=calendar("US",day+"T14:29:59Z")
        start=day+"T14:30:00Z"
        end=day+"T21:00:00Z"
        assert window["start_utc"]==start and window["end_utc"]==end==turn("US",day)["end_utc"]
        age=clock(start,start,day+"T20:59:59.999999999Z")
        assert age["event_age_ns"]==23_399_999_999_999 and not age["freshness_verified"]
        assert clock(start,end,end)["state"]=="late_receipt"
        assert clock(start,start,end)["state"]=="session_ended"
        assert clock(end,end,end)["state"]=="at_close"
    assert turn("US","2027-01-01") is None
    assert calendar("US","2026-12-31T21:00:00Z")["start_utc"]=="2027-01-04T14:30:00Z"
    return dict(official_fund_identities=2,dated_exchange_statements=1,
                verified_current_venues=0,directory_ciks=1,price_observations=0,
                regular_sessions_utc=["2026-12-30 14:30–21:00","2026-12-31 14:30–21:00"],
                classified=473,rejected=108,orders=0,research_only=True)


if __name__=="__main__":
    def offline(event,args):
        if event.startswith(("socket.","subprocess.")) or event=="os.system":
            raise RuntimeError("offline only")
    sys.addaudithook(offline)
    print(json.dumps(run(),sort_keys=True))
