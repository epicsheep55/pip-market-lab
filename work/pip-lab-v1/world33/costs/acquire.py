"""Closed one-read acquisition. Offline verification does not import or run this file."""
import hashlib
import http.client
import json
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOST = "www.ecb.europa.eu"
ROUTE = "/stats/eurofxref/eurofxref-hist-90d.xml"
LIMIT = 262144


def main():
    dest = ROOT / "first"
    dest.mkdir(exist_ok=False)  # A rerun stops before any connection, including after a failure.
    receipt = dict(source="European Central Bank", url="https://" + HOST + ROUTE,
                   terms="https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html",
                   retrieved_utc=datetime.now(UTC).isoformat(), status="unavailable",
                   requested="90 day reference XML", byte_limit=LIMIT, http=None)
    host = http.client.HTTPSConnection(HOST, timeout=18)
    try:
        host.request("GET", ROUTE, headers={"Accept": "application/xml,text/xml"})
        with host.getresponse() as reply:
            receipt.update(http=reply.status, last_modified=reply.getheader("Last-Modified"),
                           content_type=reply.getheader("Content-Type"))
            if reply.status != 200:
                raise ValueError("No usable response. Do not retry.")
            raw = reply.read(LIMIT + 1)
            length = reply.getheader("Content-Length")
            if len(raw) > LIMIT or (length is not None and int(length) != len(raw)):
                raise ValueError("Unexpected length")
            if not raw.lstrip().startswith(b"<?xml") or b"<!DOCTYPE" in raw:
                raise ValueError("Unrecognized response")
            (dest / "ecb.xml").write_bytes(raw)
            receipt.update(status="downloaded", bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())
    except Exception as exc:
        receipt["failure"] = type(exc).__name__
        if isinstance(exc, ValueError):
            receipt["detail"] = str(exc)[:100]
    finally:
        host.close()
        (dest / "Receipt.json").write_text(json.dumps(receipt, indent=2) + "\n",
                                          encoding="utf-8", newline="\n")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
