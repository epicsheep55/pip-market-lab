"""One explicit local-only copy of the freely published ECB reference-rate archive."""
import hashlib, json, sys, io, zipfile
from datetime import datetime, UTC
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parent
ZIP = ROOT / ".private" / "eurofxref-hist.zip"
URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
LIMIT = 4_000_000

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None

if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and sys.flags.dont_write_bytecode
    receipt = ROOT / "Source.json"
    if receipt.exists() or ZIP.exists():
        raise SystemExit("Existing acquisition. No network request made.")
    info = dict(url=URL, utc=datetime.now(UTC).isoformat(), source="European Central Bank",
                transformed="Same-day ILS per EUR divided by USD per EUR. No executable prices.",
                terms="https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html",
                page="https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html")
    try:
        with build_opener(NoRedirect()).open(URL,timeout=40) as f:
            info.update(http=f.status, last_modified=f.headers.get("Last-Modified"))
            assert f.status == 200
            raw = f.read(LIMIT + 1)
        assert len(raw) <= LIMIT
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert len(z.infolist()) == 1
            entry, = z.infolist()
            assert entry.filename.lower().endswith(".csv") and entry.file_size < 12_000_000
            doc = z.read(entry)
            header = doc.splitlines()[0].decode("ascii").strip().split(",")
            assert all(header.count(col) == 1 for col in ("Date", "USD", "ILS"))
            info.update(csv_name=entry.filename, csv_sha256=hashlib.sha256(doc).hexdigest(),
                        csv_bytes=len(doc), zip_sha256=hashlib.sha256(raw).hexdigest(), zip_bytes=len(raw))
        ZIP.parent.mkdir(exist_ok=True)
        ZIP.write_bytes(raw)
        info.update(outcome="acquired")
    except Exception as e:
        info.update(outcome="unavailable", reason=type(e).__name__)
        if isinstance(e, HTTPError):
            info.update(http=e.code)
    receipt.write_text(json.dumps(info,indent=2)+"\n", encoding="utf-8")
    print(receipt.read_text())
