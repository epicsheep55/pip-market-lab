"""Verify local records only. No market request, investment signal or live lookup."""
from datetime import datetime, timezone, timedelta
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
PINS = {
    "Observations.json": "e92dc58f13a908643cab00773fe91223617cd5744f201ae547eb05bab7afbdd7",
    "Market.json": "8c29a6bb6b5f575442917ddf959e68de7843ddcbe3ab7245eb9b1d5a412d4716",
    "Top.json": "44fdcd3b50c3fcaedd5d9f2b6d4dbdb90f08d4bb21a3a5cff476f27b3b0e37e8",
    "ReportReceipt.json": "1fa9fdd584ae2d87de5811860f3c22bd55c506c2782d6f9e3e058dbb15c1af09",
    "CurrentReceipt.json": "e7a47f001af5336737bc51b3cd18ceb0cbd47cab65fa398a565dedfd0e02e569",
    "Fed.json": "e3aa0e1b656bc80a47dd1cc68a184b0821e9003b1fb897b3f29ca795ffe282c9",
    "barriers/Receipt.json": "f46eef6c5c5f6f2f8d305965bda0373b402e348fe27e6bf57059de6adc0c6e70",
    "critic/Receipt.json": "f8d4eaed4cf3936e735a47ca3bd0aae638ee5c0041e500ae31d68fe9d305205c"
}


def check():
    if not __debug__:
        raise RuntimeError("Use Python without optimization.")
    data={}
    for file, digest in PINS.items():
        raw=(HERE/file).read_bytes()
        assert sha256(raw).hexdigest()==digest, file
        data[file]=json.loads(raw)
    f=data["Observations.json"]
    stamp=datetime.fromisoformat
    start=stamp("2026-12-30T14:30:00Z")
    release=stamp(f["federal_reserve"]["scheduled_minutes_utc"])
    assert f["federal_reserve"]["actual_release_time_utc"] is None
    for zone,hour in ((-5,14),(2,21)):
        assert release.astimezone(timezone(timedelta(hours=zone))).strftime("%Y-%m-%d %H:%M:%S")==f"2026-12-30 {hour}:00:00"
    assert data["Market.json"]["dated_in_session"]==0 and data["Top.json"]["dated_in_session"]==8
    first,second=data["ReportReceipt.json"],data["CurrentReceipt.json"]
    assert first["sha256"]==second["sha256"] and first["url"]==second["url"]
    link,=[x for x in data["Top.json"]["same_session"] if x["url"]==first["url"]]
    assert start < stamp(link["reported_utc"])==stamp(f["market_report_utc"])<stamp(first["started_utc"])
    for name in ("Market.json","Top.json","ReportReceipt.json","CurrentReceipt.json","Fed.json"):
        item=data[name]
        assert item["http_status"]==200 and start<stamp(item["started_utc"])<=stamp(item["seen_utc"])<release
    assert all(f[name] is None for name in ("small_cap_benchmark_change","us_advances_declines","close","issuer_specific_cause","quote_time_utc"))
    assert f["orders"]==0 and f["research_only"] is True
    for module in ("barriers/check.py","critic/check.py","critic/clock.py"):
        run_path(str(HERE/module))["check"]()
    return dict(orders=0,research_only=True,report_utc=f["market_report_utc"],
                pending_minutes_utc=f["federal_reserve"]["scheduled_minutes_utc"],
                verified_small_cap_benchmark=False,verified_exchange_breadth=False)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
