"""Bounded public US Treasury reads. Offline verification never imports this module."""
from datetime import datetime, UTC
import hashlib
from http.client import HTTPSConnection
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
HOST = "home.treasury.gov"
PATHS = {
    "robots": ("/robots.txt", 100_000),
    "docs": ("/treasury-daily-interest-rate-xml-feed", 750_000),
    "rates": ("/resource-center/data-chart-center/interest-rates/pages/xml?data=daily_treasury_bill_rates&field_tdr_date_value=2026", 2_000_000),
}


def utc():
    return datetime.now(UTC).isoformat()


def retain(path, data):
    with path.open("x",encoding="ascii",newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=True, allow_nan=False, indent=2, sort_keys=True)+"\n")


def once(stage, parse):
    path, limit = PATHS[stage]
    folder = HERE / stage
    folder.mkdir(exist_ok=False)
    receipt = {"url":"https://"+HOST+path, "limit":limit, "status":"unavailable", "requests":1}
    con = HTTPSConnection(HOST, timeout=20)
    try:
        receipt["request_start_utc"]=utc()
        con.request("GET", path)
        with con.getresponse() as response:
            receipt.update(http=response.status, date=response.getheader("Date"), headers_utc=utc(),
                           last_modified=response.getheader("Last-Modified"),
                           content_type=response.getheader("Content-Type"))
            if response.status != 200:
                raise ValueError("Unsuccessful response")
            raw=response.read(limit+1)
            receipt.update(received_utc=utc(), bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
            if len(raw) > limit or int(response.getheader("Content-Length",str(len(raw)))) != len(raw):
                raise ValueError("Size check")
            facts = parse(raw)
            retain(folder/"Facts.json", facts)
            receipt.update(status="retained", facts_sha256=hashlib.sha256((folder/"Facts.json").read_bytes()).hexdigest())
    except Exception as exc:
        receipt.update(error=type(exc).__name__,reason=str(exc)[:120] if type(exc) is ValueError else None)
    finally:
        con.close()
        receipt["closed_utc"]=utc()
        retain(folder/"Receipt.json",receipt)
    return receipt
