"""One deliberate SEC archive observation. No raw archive writes. No operation on import."""
from collections import Counter
from datetime import datetime, UTC
from hashlib import sha256
from http.client import HTTPSConnection
from io import BytesIO
import json
from pathlib import Path
from runpy import run_path
import re
from time import monotonic
from zipfile import ZipFile

HOME=Path(__file__).resolve().parent
URL="https://www.sec.gov/files/dera/data/crowdfunding-offerings-data-sets/2026q3_cf.zip"
PIN="9aab8e49c9d466169d68af18b90a18797d88520e9d516ec81b147884e7be335d"
FIELDS={
  "FORM_C_SUBMISSION":("ACCESSION_NUMBER","SUBMISSION_TYPE","FILING_DATE","CIK","FILE_NUMBER"),
  "FORM_C_ISSUER_INFORMATION":("ACCESSION_NUMBER","NAMEOFISSUER"),
  "FORM_C_DISCLOSURE":("ACCESSION_NUMBER","SECURITYOFFEREDTYPE","SECURITYOFFEREDOTHERDESC"),
}
MAX=29_999_999


def stamp():
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00","Z")


def save(path,blob):
    with path.open("xb") as f:
        f.write(blob)


def doc(o):
    return (json.dumps(o,sort_keys=True,indent=2)+"\n").encode("ascii")


def need(test):
    if not test:
        raise ValueError("cf_scope")


def download(receipt):
    host="www.sec.gov"
    c=HTTPSConnection(host,443,timeout=15)
    start=monotonic()
    try:
        c.request("GET",URL.removeprefix("https://"+host),headers={
              "User-Agent":"Pip-Research/1.0 (automated public Regulation CF archive study, private noncommercial use)",
              "Accept-Encoding":"identity","Connection":"close","Accept":"application/zip,*/*"})
        with c.getresponse() as r:
            receipt["http"]=r.status
            need(r.status==200 and r.getheader("Content-Encoding","identity")=="identity")
            length=r.getheader("Content-Length")
            if length is not None:
                need(length.isdigit() and 0<int(length)<=MAX)
            raw=bytearray()
            while len(raw)<=MAX and monotonic()-start<22:
                part=r.read(min(MAX+1-len(raw),65536))
                if not part:
                    break
                raw.extend(part)
            need(len(raw)<=MAX and monotonic()-start<22 and (length is None or len(raw)==int(length)))
            need(raw.startswith(b"PK\x03\x04"))
            receipt.update(archive_sha256=sha256(raw).hexdigest(),bytes=len(raw),retrieved_utc=stamp())
            return raw
    finally:
        c.close()


def restricted(archive):
    result={}
    with ZipFile(BytesIO(archive)) as z:
        need(len(z.infolist())<=32)
        for key,columns in FIELDS.items():
            found=[x for x in z.infolist() if x.filename.rsplit("/",1)[-1].upper() in (key+".TXT",key+".TSV")]
            need(len(found)==1 and 0<found[0].file_size<=9_000_000)
            with z.open(found[0]) as f:
                lines=f.read(9_000_001).decode("utf-8-sig").splitlines()
            header=[x.strip().upper() for x in lines[0].split("\t")]
            need(all(header.count(x)==1 for x in columns))
            indices=[header.index(x) for x in columns]
            selected=[]
            for raw in lines[1:]:
                if not raw.strip():
                    continue
                values=raw.split("\t")
                need(len(values)==len(header))
                selected.append(tuple(values[i].strip() for i in indices))
            result[key]=selected
    return result


def diagnostic(blob):
    """Only public table shape, never raw values."""
    with ZipFile(BytesIO(blob)) as z:
        for info in z.infolist():
            base=info.filename.rsplit("/",1)[-1].upper()
            if any(x in base for x in FIELDS) and info.file_size<=9_000_000:
                with z.open(info) as f:
                    source=f.read().decode("utf-8-sig",errors="replace").splitlines()
                keys={x.strip().upper() for x in source[0].split("\t")}
                print("Shape",re.sub("[^A-Z0-9_.-]","",base)[:60],
                      "rows",len(source)-1,"widths",dict(Counter(line.count("\t")+1 for line in source)),
                      "selected",sorted(keys & set(sum(FIELDS.values(),()))),flush=True)


def observe():
    reg=json.loads((HOME/"Registered.json").read_bytes())
    need(reg["plan_sha256"]==sha256((HOME/"Plan.md").read_bytes()).hexdigest()==PIN)
    dest=HOME/"first"
    dest.mkdir()
    rec=dict(reg,started_utc=stamp(),url=URL,status="unavailable")
    need(rec["started_utc"]>reg["registered_utc"])
    save(dest/"opening.json",doc(rec))
    try:
        raw=download(rec)
    except Exception:
        save(dest/"archive.json",doc(rec))
        print("Single request unavailable",rec.get("http"))
        return
    save(dest/"archive.json",doc(dict(rec,status="received")))
    print("Receipt",rec["http"],rec["bytes"],rec["archive_sha256"],flush=True)
    diagnostic(raw)
    # Keep original bytes only in memory until the one sanitized projection is complete.
    while True:
        cmd=input("Projection control> ").strip()
        if cmd=="discard":
            return
        if cmd not in ("shape","preview","project"):
            continue
        try:
            tables=run_path(str(HOME/"observe.py"))["restricted"](raw)
            if cmd=="shape":
                forms=Counter(k[1] for k in tables["FORM_C_SUBMISSION"] if re.fullmatch(r"C[-/A-Z]*",k[1]))
                print("Form counts",dict(forms),flush=True)
                for key,items in tables.items():
                    print(key,len(items),dict(Counter(len(t[0]) for t in items)),flush=True)
                continue
            lib=run_path(str(HOME/"project.py"))
            data,summary=lib["project"](tables)
            print(json.dumps(summary,sort_keys=True),flush=True)
            if cmd=="project":
                summary["projection_sha256"]=sha256(data).hexdigest()
                save(dest/"projected.jsonl",data)
                save(dest/"projection.json",doc(summary))
                return
        except Exception as exc:
            import traceback
            print("Schema hold",type(exc).__name__,
                  [t.lineno for t in traceback.extract_tb(exc.__traceback__)],flush=True)


if __name__=="__main__":
    observe()
