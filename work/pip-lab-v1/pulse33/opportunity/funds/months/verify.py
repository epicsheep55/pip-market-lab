"""Check the frozen public SPY receipt without external requests or file writes."""
from datetime import date, datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent


def read(filename, digest):
    raw = (HERE / filename).read_bytes()
    assert sha256(raw).hexdigest() == digest, filename
    return json.loads(raw)


def run():
    initial = read("First.json", "5f08ee72b5945e498c89bd7d5a06d2a2037470986fb982f5352e616824ae8e3b")
    fund = read("Source.json", "b392193d45d7e0e0e3c10cd0538c24e8f2629f69b007c29d2778a132e08005a2")
    records = [*initial, fund]
    assert [r["http"] for r in records] == [200, 200, 404, 200]
    assert initial[2]["sha256"] is None and initial[2]["location"] == ""
    assert len(set(r["url"] for r in records)) == 4
    prev = None
    for r in records:
        url = urlsplit(r["url"])
        assert (url.scheme, url.netloc, url.query, url.fragment) == ("https", "www.ssga.com", "", "")
        start, end = (datetime.fromisoformat(r[k]) for k in ("started_utc","received_utc"))
        assert (prev is None or prev < start) and start < end
        prev = end
        if r["http"] == 200:
            assert re.fullmatch("[0-9a-f]{64}", r["sha256"]) and r["bytes"] > 0
    assert fund["url"] in (HERE/"FactPlan.md").read_text(encoding="utf-8")
    assert fund["sha256"] == "b4daa578ceb976dc6debab7e7b202ccf282f17d291fe31d9fe2240d4becbdcfa"
    assert (fund["content_type"], fund["bytes"], fund["pages"]) == ("application/pdf", 230645, 3)
    assert datetime.fromisoformat(fund["reviewed_utc"]) >= prev
    age = (prev.date() - date.fromisoformat(fund["as_of"])).days
    assert age == 91 and fund["symbol"] == "SPY" and fund["fund_type"] == "ETF"
    assert fund["identity_pages"] == [1, 2] and fund["legal_form_pages"] == [1, 3]
    unknown = ("primary_venue", "primary_mic", "cik", "class_id", "series_id",
               "legal_sponsor", "live_eligibility")
    assert all(fund[field] is None for field in unknown)
    assert not (fund["retained_pdf"] or fund["prices_collected"] or fund["holdings_collected"])
    return dict(symbol="SPY", legal_form=fund["legal_form"],
                as_of=fund["as_of"], age_calendar_days=age, documents_verified=1,
                missing_documents=1, primary_venue=None, unresolved=list(unknown),
                retained_document=False, offline_pdf_digest_recomputed=False,
                prices=0, holdings=0, orders=0)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
