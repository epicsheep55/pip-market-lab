"""One SEC bulk archive after its official index and SIC documentation. No calls on import."""
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
from http.client import HTTPSConnection
import json
from pathlib import Path
import re
import time
from urllib.parse import urljoin

HOME = Path(__file__).resolve().parent
HOST = "www.sec.gov"
BASE = "https://" + HOST
INDEX = "/data-research/sec-markets-data/financial-statement-data-sets"
TABLE = "/search-filings/standard-industrial-classification-sic-code-list"
LABEL = "Pip-Research/1.0 (automated public SEC industry study, private noncommercial use)"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def store(name, data):
    with (HOME/name).open("x", encoding="utf-8", newline="\n") as out:
        out.write(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False)+"\n")


def read(page, label, cap, seconds):
    # No redirects or retries. Every attempt leaves an exclusive receipt.
    assert page in (INDEX, TABLE) or re.fullmatch(
        r"/files/(?:[a-zA-Z0-9._-]+/)*2026q3\.zip", page)
    deadline = time.monotonic()+seconds
    receipt = {"url": BASE+page, "started_utc":now(), "cap":cap}
    with (HOME/label).open("x", encoding="utf-8", newline="\n") as report:
        conn = HTTPSConnection(HOST, timeout=16)
        try:
            conn.request("GET",page,headers={
                "User-Agent":LABEL,"Accept-Encoding":"identity",
                "Accept":"text/html" if page in (TABLE,INDEX) else "application/zip, application/octet-stream",
                "Connection":"close"})
            reply = conn.getresponse()
            receipt.update(http=reply.status, length=reply.getheader("Content-Length"),
                           type=reply.getheader("Content-Type"))
            if reply.status != 200 or reply.getheader("Content-Encoding","identity")!="identity":
                raise ValueError("HTTP response unsupported")
            if receipt["length"] is not None and not 0<int(receipt["length"])<=cap:
                raise ValueError("length unsupported")
            data=bytearray()
            while True:
                block=reply.read(min(131072,cap+1-len(data)))
                if time.monotonic()>deadline:
                    raise TimeoutError("deadline")
                if not block:
                    break
                data.extend(block)
                if len(data)>cap:
                    raise ValueError("size cap")
            if receipt["length"] and int(receipt["length"])!=len(data):
                raise ValueError("truncated")
            receipt.update(bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),result="received")
            return data
        except Exception as exc:
            receipt.update(result="held",error=type(exc).__name__)
            raise
        finally:
            conn.close()
            receipt["retrieved_utc"]=now()
            report.write(json.dumps(receipt,indent=2,sort_keys=True)+"\n")


class Cells(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows=[]
        self.row=[]
        self.cell=None
        self.links=[]
    def handle_starttag(self, tag, attrs):
        if tag=="tr":
            self.row=[]
        if tag in ("td","th"):
            self.cell=[]
        if tag=="a":
            self.links.append(dict(attrs).get("href") or "")
    def handle_endtag(self, tag):
        if tag in ("td","th") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell=None
        if tag=="tr":
            self.rows.append(self.row)
            self.row=[]
    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)


def docs():
    page=Cells()
    page.feed(read(INDEX, "Index.json", 2_000_000,25).decode())
    urls={urljoin(BASE+INDEX,l) for l in page.links if "2026q3.zip" in l}
    assert len(urls)==1 and all(u.startswith(BASE+"/files/") for u in urls)
    record=next(row for row in page.rows if row and row[0]=="2026 Q3")
    assert record[1]=="ZIP" and re.fullmatch(r"[0-9.]+ MB",record[2])
    assert float(record[2].split()[0])*1048576<120_000_000
    store("Package.json",dict(url=urls.pop(),quarter=record[0],reported_size=record[2]))
    time.sleep(0.25)
    codes=Cells()
    codes.feed(read(TABLE,"SicTable.json",2_000_000,25).decode())
    valid=sorted({r[0].zfill(4) for r in codes.rows if len(r)==3 and re.fullmatch(r"[0-9]{3,4}",r[0])})
    if not (350<len(valid)<600 and "0100" in valid and "2834" in valid):
        raise ValueError("SIC table not recognized")
    store("codes.json",valid)
    print(len(valid), record)

