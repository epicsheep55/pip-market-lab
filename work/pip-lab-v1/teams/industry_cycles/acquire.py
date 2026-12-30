"""One bounded original retrieval for a private academic-style study.

For replication, check the current library terms before obtaining a copy.
The original receipt and archive cannot be overwritten by this program.
"""
import hashlib
import io
import json
from datetime import datetime, timezone
from http.client import HTTPSConnection
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
LIB = "mba.tuck.dartmouth.edu"
FILE = "12_Industry_Portfolios_CSV.zip"
PATH = "/pages/faculty/Ken.French/ftp/" + FILE
DEST = ROOT / ".private" / FILE
RECEIPT = ROOT / "Source.json"
LIMIT = 2_000_000

def digest(data):
    return hashlib.sha256(data).hexdigest()

def main():
    assert not DEST.exists() and not RECEIPT.exists()
    assert digest((ROOT / "Plan.md").read_bytes()) == json.loads((ROOT / "Protocol.json").read_text())["plan_sha256"]
    connection = HTTPSConnection(LIB, timeout=25)
    try:
        connection.request("GET", PATH, headers={"User-Agent": "Private academic-style industry statistics/1.0"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError("Stopped at HTTP " + str(response.status))
        if int(response.getheader("Content-Length","0")) > LIMIT:
            raise ValueError("Remote file over budget")
        data = response.read(LIMIT + 1)
        if len(data)>LIMIT:
            raise ValueError("File too large")
        with ZipFile(io.BytesIO(data)) as zf:
            member, = zf.infolist()
            assert member.filename.lower() == "12_industry_portfolios.csv" and member.file_size < 5_000_000
            payload = zf.read(member)
        receipt = {
            "source": "https://" + LIB + PATH,
            "library": "https://" + LIB + "/pages/faculty/Ken.French/data_library.html",
            "details": "https://" + LIB + "/pages/faculty/ken.french/Data_Library/det_12_ind_port.html",
            "rights": "Academic-style summary statistics and figures permitted for others, no redistribution. Check for revisions before any replication.",
            "download_utc": datetime.now(timezone.utc).isoformat(),
            "server_last_modified": response.getheader("Last-Modified"),
            "http_status": response.status,
            "zip_size": len(data),
            "csv_size": len(payload),
            "member": member.filename,
            "zip_sha256": digest(data),
            "csv_sha256": digest(payload),
            "acquire_sha256": digest(Path(__file__).read_bytes())
        }
        DEST.parent.mkdir(exist_ok=True)
        (DEST.parent / ".gitignore").write_text("*\n", encoding="utf-8")
        with DEST.open("xb") as f:
            f.write(data)
        with RECEIPT.open("x", encoding="utf-8") as f:
            json.dump(receipt, f, indent=2)
            f.write("\n")
        print(json.dumps(receipt,indent=2))
    finally:
        connection.close()

if __name__ == "__main__":
    main()
