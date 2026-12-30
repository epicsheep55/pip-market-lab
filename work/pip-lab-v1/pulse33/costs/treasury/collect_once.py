"""One-shot public Treasury data acquisition. Never imported by the offline scripts."""
from datetime import datetime, UTC
import hashlib
from http.client import HTTPSConnection
import json
from pathlib import Path
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent
HOST = "api.fiscaldata.treasury.gov"
PATH = "/services/api/fiscal_service/v1/accounting/od/auctions_query?" + urlencode({
    "filter": "security_type:eq:Bill,auction_date:gte:2025-10-01,auction_date:lte:2025-12-31",
    "sort": "auction_date", "page[size]": "200", "format": "json",
})
LIMIT = 2 * 1024 * 1024


def now():
    return datetime.now(UTC).isoformat()


def write(path, document):
    with path.open("x", encoding="ascii", newline="\n") as out:
        out.write(json.dumps(document, sort_keys=True, indent=2, ensure_ascii=True, allow_nan=False)+"\n")


def main():
    directory = ROOT / "first"
    directory.mkdir(exist_ok=False)
    receipt = dict(host=HOST, url="https://"+HOST+PATH, status="unavailable",
                   requests=1, byte_limit=LIMIT, plan_sha256=hashlib.sha256((ROOT/"Plan.md").read_bytes()).hexdigest())
    conn = HTTPSConnection(HOST, timeout=18)
    try:
        receipt["request_start_utc"] = now()
        conn.request("GET", PATH, headers={"Accept":"application/json"})
        with conn.getresponse() as reply:
            receipt.update(http=reply.status, date_header=reply.getheader("Date"),
                           content_type=reply.getheader("Content-Type"), headers_utc=now())
            if reply.status != 200:
                raise ValueError("Response not accepted")
            body = reply.read(LIMIT + 1)
            receipt.update(received_utc=now(), bytes=len(body), sha256=hashlib.sha256(body).hexdigest())
            if len(body) > LIMIT or int(reply.getheader("Content-Length", str(len(body)))) != len(body):
                raise ValueError("Length mismatch")
            data = json.loads(body)
            raw, meta = data["data"], data["meta"]
            receipt.update(total=meta.get("total-count"), pages=meta.get("total-pages"), rows=len(raw))
            if not raw or len(raw) != meta.get("total-count") or meta.get("total-pages") != 1:
                raise ValueError("Incomplete one-page result")
            selected = [r for r in raw if r["security_type"] == "Bill" and
                        r["security_term"].lower().replace(" ", "-") == "4-week"]
            if not selected:
                raise ValueError("No 4-week auctions")
            keys = [k for k in raw[0] if k in ("security_type","security_term","auction_date",
                    "issue_date","maturity_date","cusip","record_date","int_rate","price_per100") or
                    k.startswith(("price_","high_","min_bid","multiple","minimum_bid","announc"))]
            projected = [{k:r[k] for k in keys} for r in selected]
            write(directory / "Auctions.json", projected)
            receipt.update(status="retained", four_week=len(selected), keys=keys,
                           retained_sha256=hashlib.sha256((directory/"Auctions.json").read_bytes()).hexdigest())
    except Exception as exc:
        receipt.update(error=type(exc).__name__, reason=str(exc)[:110] if type(exc) is ValueError else None)
    finally:
        conn.close()
        receipt["closed_utc"] = now()
        write(directory/"Receipt.json",receipt)
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
