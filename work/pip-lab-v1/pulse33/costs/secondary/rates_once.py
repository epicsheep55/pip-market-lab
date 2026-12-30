"""Single authorized public XML read. Keep only dates needed for coverage and test rates."""
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
import re
from runpy import run_path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parent


def parse(raw):
    if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("Invalid document type")
    feed = ElementTree.fromstring(raw)
    properties = feed.findall(".//{*}properties")
    keys = sorted({x.tag.rsplit("}",1)[-1] for p in properties for x in p})
    if not keys or len(properties)>300:
        raise ValueError("Invalid XML property blocks")
    targets = {str(date(2026,2,18) + timedelta(days=35*i-j))
               for i in range(9) for j in (7,28)}
    records, dates = [], []
    datekey = next((key for key in ("QUOTE_DATE","NEW_DATE","RECORD_DATE","DATE") if key in keys),None)
    for p in properties:
        fields={child.tag.rsplit("}",1)[-1]:child.text for child in p}
        if len(fields)!=len(p):
            raise ValueError("Duplicate data element")
        stamp=fields.get(datekey)
        day=stamp[:10] if stamp else None
        dates.append(day)
        if day in targets:
            records.append(dict(day=day,fields={k:v for k,v in fields.items() if
                           re.search(r"(?<![0-9])4[_ -]?(?:WK|WEEK)", k, re.I)}))
    return dict(entries=len(properties),tags=keys,datekey=datekey,calendar=dates,observations=records,
                plan_sha256=hashlib.sha256((ROOT/"Plan.md").read_bytes()).hexdigest())


if __name__=="__main__":
    for stage in ("robots","docs","policy"):
        evidence=json.loads((ROOT/stage/"Receipt.json").read_bytes())
        assert evidence["status"]=="retained" and evidence["http"]==200
    assert (ROOT/"Plan.md").is_file()
    print(run_path(str(ROOT/"public.py"))["once"]("rates",parse))
