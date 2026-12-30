"""Single public SDMX metadata request. Never run by offline replay."""
from datetime import datetime, UTC
from http.client import HTTPSConnection
from hashlib import sha256
import json
from xml.etree import ElementTree as ET

HOST="edge.boi.gov.il"
PATH="/FusionEdgeServer/sdmx/v2/structure/dataflow/BOI"


def clock():
    return datetime.now(UTC).isoformat(timespec="seconds")


def once():
    out = dict(host=HOST, path=PATH, request_utc=clock(), quote_rows=0)
    c = HTTPSConnection(HOST, timeout=12)
    try:
        c.request("GET",PATH,headers={"User-Agent":"PipResearch/1.0 (public dataflow directory)",
                                     "Accept":"application/vnd.sdmx.structure+xml;version=2.1, application/xml;q=0.8"})
        r = c.getresponse()
        out.update(status=r.status, server_date=r.getheader("Date"), media_type=r.headers.get_content_type())
        if r.status!=200:
            out["outcome"]="stopped_http"
            return out
        if not out["media_type"].endswith("xml"):
            out["outcome"]="stopped_non_xml"
            return out
        raw=r.read(2_000_001)
        if len(raw)>2_000_000 or b"<!DOCTYPE" in raw.upper():
            out["outcome"]="stopped_size_or_dtd"
            return out
        tree=ET.fromstring(raw)
        flows={}
        for flow in tree.findall(".//{*}Dataflow"):
            if flow.get("agencyID")!="BOI":
                continue
            key=flow.attrib["id"]
            labels=[e.text for e in flow.findall("{*}Name") if e.text]
            if key in flows or not labels:
                raise ValueError("ambiguous flow")
            flows[key]=labels[0]
        out.update(outcome="metadata_only" if flows else "unknown_coverage",
                   source_sha256=sha256(raw).hexdigest(),flows=flows)
    except (OSError,ET.ParseError,KeyError,ValueError) as exc:
        out.update(outcome="stopped_exception",error=type(exc).__name__)
    finally:
        c.close()
        out["receipt_utc"]=clock()
    return out


if __name__=="__main__":
    print(json.dumps(once(),sort_keys=True))
