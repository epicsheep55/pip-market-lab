"""Pinned, local-only display tests. This never collects data or writes source records."""
from hashlib import sha256
from pathlib import Path
import json

HERE=Path(__file__).resolve().parent
INPUTS={
    "dataset/first":("98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2",
                     "02262e9fd2b79f35ee3f35948a0ed4a531733a353d5e1dc9c949b3224cac90c9"),
    "opportunity/first":("7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b",
                         "076c736d27bb546454063e4b318f5c7665d61f8a014720ec0c0d69ad951a6434"),
    "execution/first":("ad6549a40514f18a6633a083d594f30ee594009216bac3761da22f51f28d39fe",
                       "580cd423f9afce993f860644c82586fa9beb53872660d040ef8efe783640164d"),
    "dataset/history":("362509cb3a9cfe51e35034848a15bcd572454e2bfc71b8325cad9db86b167969",
                       "a066827d2997027091048af278243cc4d471352adccc3b29c7de5575b06cdf58"),
    "opportunity/regions/first":("4a89a8f7d0b6c9a0cbc11793efefc0fd5f2835da6b9ea4b02da99e2cb4f3f027",
                                 "c9e6a221b8eec80f081cec7e671611f8b59c6cd984247635f44b955bba270704")
}


def read(name):
    rows,meta=[(HERE.parent/name/f).read_bytes() for f in ("rows.jsonl","source.json")]
    assert tuple(sha256(b).hexdigest() for b in (rows,meta))==INPUTS[name],name
    source=json.loads(meta)
    records=[json.loads(b) for b in rows.splitlines() if b.strip()]
    assert len(records)==source["rows"] and all(x["source"]==source["source"] for x in records)
    return source,records


def key(row):
    return tuple(row[k] for k in ("country","venue","symbol","issuer_id","kind","name"))


def observed(regions=False):
    # The timestamp identifies this fixed reproducibility snapshot, not a trading date.
    sources,rows=[],[]
    for name in ("dataset/first","opportunity/first","execution/first"):
        meta,records=read(name)
        sources.append(meta)
        rows.extend(records)
    assert len(rows)==10795
    indexed={key(r):r for r in rows if r["source"]=="us_directory"}
    hist,entries=read("dataset/history")
    assert hist["source"]=="sec_ftd" and len(entries)==len({key(r) for r in entries})==3531
    assert len(indexed)==8852
    sources.append(hist)
    linked=0
    for ref in entries:
        row=indexed[key(ref)]
        if ref["price"] is None:
            continue
        assert row["price"] is None and ref["currency"]=="USD" and ref["price_kind"]=="reference"
        assert ref["date_basis"]=="inferred_previous_us_session"
        row.update(price_source="sec_ftd",timing="Nov 2026 · estimated session",
                   **{k:ref[k] for k in ("price_kind","price","asof","currency")})
        linked+=1
    assert linked==3517
    if regions:
        meta,records=read("opportunity/regions/first")
        sources.append(meta)
        rows.extend(records)
    return dict(mode="observed",rows=rows,sources=sources,generated_utc="2026-12-30T15:41:00Z")
