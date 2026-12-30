"""One authorized Bank of Israel press index attempt after the empty homepage discovery."""
from pathlib import Path
import json,runpy

HERE=Path(__file__).resolve().parent
INDEX="https://www.boi.org.il/en/communication-and-publications/press-releases/"


def inspect():
    folder=HERE/"discovery"
    first=json.loads((folder/"home.json").read_bytes())
    if first["status"]!="received" or first["official_rss_links"]!=[]:
        raise ValueError("not the approved fallback")
    rc=runpy.run_path(str(HERE/"discovery.py"))
    with (folder/"index.json").open("x",encoding="utf8",newline="\n") as f:
        result,body=rc["T"]["fetch"](INDEX,[INDEX],html=True)
        result["official_rss_links"]=[]
        if body:
            doc=rc["Directory"](INDEX)
            doc.feed(body.decode("utf8","replace"))
            result["official_rss_links"]=sorted(set(doc.links))[:36]
        json.dump(result,f,sort_keys=True,indent=2)
    return result
