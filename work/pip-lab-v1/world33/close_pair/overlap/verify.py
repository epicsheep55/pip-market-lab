"""Independent inventory checks. All price and provenance fields are fictitious."""
import ast
from collections import Counter
import csv
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
WORLD = HERE.parents[1]
PINS = {
    "dataset/first/rows.jsonl":"98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2",
    "opportunity/first/rows.jsonl":"7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b",
    "dataset/first/source.json":"02262e9fd2b79f35ee3f35948a0ed4a531733a353d5e1dc9c949b3224cac90c9",
    "opportunity/first/source.json":"076c736d27bb546454063e4b318f5c7665d61f8a014720ec0c0d69ad951a6434",
}
HEADER = ("country,venue,symbol,instrument_id,currency,unit,asof,price,prior_asof,prior,"
          "source_id,source_ref,published_utc,retrieved_utc,price_kind,adjustment,continuity,authorized").split(",")
ASOF = "2026-12-30T15:36:22Z"
LATEST = dict(US="2026-12-29",IL="2026-12-30")


def pinned(name):
    data = (WORLD/name).read_bytes()
    if sha256(data).hexdigest()!=PINS[name]:
        raise ValueError("inventory pin mismatch: "+name)
    return data


def inventory():
    def records(path):
        data = [json.loads(line) for line in pinned(path).splitlines()]
        meta = json.loads(pinned(path.replace("rows.jsonl","source.json")))
        assert meta["hashes"]["rows.jsonl"]==PINS[path] and meta["rows"]==len(data)
        assert datetime.fromisoformat(meta["retrieved_utc"])<datetime.fromisoformat(ASOF)
        # No economic observations in the directory inputs.
        assert all(x["price"] is x["prior"] is None for x in data)
        assert len({x["symbol"] for x in data})==len(data)
        return {x["symbol"]:x for x in data}
    us,il = (records(k+"/first/rows.jsonl") for k in ("dataset","opportunity"))
    # Pin exactly the adverse tuples, independent of unrelated page checks.
    tree = ast.parse((WORLD/"challenge/static/snapshot.py").read_bytes())
    old, = [ast.literal_eval(a.value) for a in tree.body if isinstance(a,ast.Assign)
            and len(a.targets)==1 and ast.unparse(a.targets[0])=="older"]
    assert old=={("IL","XTAE","RADA","BBG00Z2WSFL2"),("CA","XTSE","AXU","BBG000BB9KX2")}
    stale = {s for s,x in il.items() if (x["country"],x["venue"],s,x["figi"]) in old}
    assert stale=={"RADA"}
    assert (len(us),len(il))==(8852,537)
    assert all(r["source"]=="openfigi_xtae" and r["venue"]=="XTAE" and r["exch_code"]=="IT"
               and r["country"]=="IL" and r["kind"]=="common" for r in il.values())
    listing = {r["figi"] for r in il.values()}
    other = {r[k] for k in ("shareclass_figi","composite_figi") for r in il.values()}
    assert len(listing)==537 and not (listing & other)
    us_ok = {s for s,x in us.items() if
             x["country"]=="US" and x["venue"]=="XNAS" and x["provider"]=="nasdaq"
             and x["kind"] in {"common","adr","reit"}
             and x["financial_status"]==x["etf_flag"]==x["nextshares"]=="N"
             and re.fullmatch(r"sec:cik:[0-9]{10}",x["issuer_id"] or "")}
    il_ok = {s for s in il if re.fullmatch(r"[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)?",s)}-stale
    assert set(il)-il_ok=={"1804199D","1915344D","RADA"}
    issuers = Counter(us[s]["issuer_id"] for s in us_ok)
    classes = Counter(us[s]["kind"] for s in us_ok)
    assert classes==dict(common=2732,adr=158,reit=3)
    assert Counter(issuers.values())=={1:2862,2:14,3:1}
    assert len(us_ok & il_ok)==59 and "AMD" in us_ok & il_ok
    assert us["AMD"]["name"]!=il["AMD"]["name"]
    assert sorted(s for s in il_ok if "-" in s)==["GVEL-M","IBIS-M","RAYG-M","STRK-M"]
    counts = dict(us=len(us_ok),il=len(il_ok),excluded_us=len(us)-len(us_ok),
                  excluded_il=len(il)-len(il_ok),us_by_kind=dict(sorted(classes.items())),
                  ciks=len(issuers),multi_symbol_ciks=sum(n>1 for n in issuers.values()),
                  shared_symbols=len(us_ok & il_ok),historical_il=len(stale))
    return us,il,counts,(us_ok,il_ok)


def sample(record,**changes):
    domestic = record["country"]=="US"
    return dict(country=record["country"],venue=record["venue"],symbol=record["symbol"],
                instrument_id=record["issuer_id"] if domestic else record["figi"],
                currency="USD" if domestic else "ILS",unit="major",
                asof=LATEST[record["country"]],prior_asof="2026-12-28" if domestic else "2026-12-29",
                price="18.79" if domestic else "64.31",prior="18.31" if domestic else "61.79",
                source_id="synthetic",source_ref="test_case_001",
                published_utc="2026-12-29T21:01:00Z" if domestic else "2026-12-30T15:34:00Z",
                retrieved_utc="2026-12-30T15:36:00Z",price_kind="close",
                adjustment="unadjusted",continuity="verified_no_actions",authorized="yes") | changes


def encode(rows):
    output = StringIO(newline="")
    writer = csv.DictWriter(output,fieldnames=HEADER,lineterminator="\r\n")
    writer.writeheader()
    writer.writerows(rows)
    return output.getvalue().encode("utf-8")


def check(import_pairs):
    if not __debug__:
        raise ValueError("Assertions required")
    us,il,counts,scope = inventory()
    groups = dict(valid_batches=0,valid_rows=0,rejected_batches=0)
    def valid(*rows):
        result = import_pairs(encode(rows),ASOF)
        assert result["status"]=="ok" and not result["errors"],result["errors"]
        assert result["latest"]==LATEST and len(result["rows"])==len(rows)
        assert result["synthetic"] is True and result["realtime"] is False
        def key(x):
            return x["country"],x["venue"],x["symbol"]
        by = {key(r):r for r in result["rows"]}
        assert len(by)==len(rows) and set(by)=={key(x) for x in rows}
        for i,x in enumerate(rows,2):
            out = by[key(x)]
            source = (us if x["country"]=="US" else il)[x["symbol"]]
            assert out["input_line"]==i and out["synthetic"] is True
            assert out["instrument_id"]==x["instrument_id"] and out["issuer_id"]==source["issuer_id"]
            assert out["raw_unit"]==x["unit"] and out["unit"]=="major"
            if x["country"]=="IL":
                assert out["figi"]==source["figi"] and out["shareclass_figi"]==source["shareclass_figi"]
            assert out["kind"]==source["kind"] and out["currency"]==x["currency"]
            assert out["asof"]==x["asof"] and out["prior_asof"]==x["prior_asof"]
            for field in ("price","prior"):
                assert type(out[field]) is str
                assert Decimal(out[field])==Decimal(x[field])/(100 if x["unit"]=="agorot" else 1)
        groups["valid_batches"] += 1
        groups["valid_rows"] += len(rows)
    def invalid(reason,*rows):
        result = import_pairs(encode(rows),ASOF)
        assert result["status"]=="rejected" and result["rows"]==[] and result["errors"],reason
        assert result["error_count"]==len(result["errors"])==1,reason
        error = result["errors"][0]
        assert type(error["line"]) is int and error["line"] in range(2,2+len(rows)),reason
        assert type(error["code"]) is str and error["code"],reason
        if reason.startswith("excluded"):
            assert error==dict(line=3,code="unsupported_listing"),(reason,error)
        if reason.startswith("same listing"):
            assert error==dict(line=3,code="duplicate_listing"),(reason,error)
        groups["rejected_batches"] += 1

    amd = sample(us["AMD"])
    local = sample(il["AMD"])
    subunits = dict(local,unit="agorot",price="6431",prior="6179")
    valid(amd,subunits,sample(us["NICE"]),sample(il["NICE"]),sample(us["GOOD"]))
    valid(local,amd)
    valid(*(sample(us[s]) for s in ("BATRA","BATRK","LBTYA","LBTYB","LBTYK")))
    valid(*(sample(il[s]) for s in sorted(il) if "-" in s))
    invalid("same listing with different units",local,subunits)
    invalid("same listing with changed observation",amd,dict(amd,price="19.71"))
    for s in ("RADA","1804199D","1915344D"):
        invalid("excluded IL "+s,amd,sample(il[s]))
    for s in ("BITA","ARCC","GOOG","ACGLN","AACIU","ABOS","AAME","AGRZ","AAAU","CECO","ICL"):
        invalid("excluded US "+s,local,sample(us[s]))
    invalid("missing issuer cannot borrow one",sample(us["ADSE"],instrument_id=amd["instrument_id"]))
    invalid("NYSE cannot be assigned to Nasdaq",sample(us["TEVA"],venue="XNAS"))
    for title,change in (
        ("composite",dict(instrument_id=il["AMD"]["composite_figi"])),
        ("shareclass",dict(instrument_id=il["AMD"]["shareclass_figi"])),
        ("other listing",dict(instrument_id=il["NICE"]["figi"])),
        ("same US ticker",dict(instrument_id=amd["instrument_id"])),
        ("country",dict(country="US")),("alias",dict(venue="TASE")),("venue",dict(venue="XNAS")),
        ("unlisted",dict(symbol="ZZZZZZ")),("case",dict(symbol="amd")),
        ("wrong currency",dict(currency="USD")),("unit spelling",dict(unit="agora")),
        ("wrong prior session",dict(prior_asof="2026-12-28")),("prior absent",dict(prior=""))):
        invalid("IL "+title,amd,local|change)
    for title,change in (
        ("CIK only",dict(instrument_id=amd["instrument_id"].split(":")[-1])),
        ("wrong CIK",dict(instrument_id=us["AAPL"]["issuer_id"])),
        ("FIGI",dict(instrument_id=local["instrument_id"])),
        ("NYSE alias",dict(venue="NYSE")),("Nasdaq alias",dict(venue="NASDAQ")),
        ("country",dict(country="IL")),("subunits",dict(unit="agorot")),
        ("wrong currency",dict(currency="ILS")),("unlisted",dict(symbol="ZZZZZZ")),
        ("same date prior",dict(prior_asof=amd["asof"])),("invalid prior",dict(prior="0"))):
        invalid("US "+title,amd|change,local)
    # Exercise every inventory tuple in two bounded fictional batches. Supply
    # a made-up CIK on missing-issuer exclusions to isolate the listing gate.
    yes,no = [],[]
    for market,symbols in zip((us,il),scope,strict=True):
        for name,record in market.items():
            x = sample(record)
            if not x["instrument_id"]:
                x["instrument_id"]="sec:cik:9999999999"
            (yes if name in symbols else no).append(x)
    selected = dict(groups)
    valid(*yes)
    refused = import_pairs(encode(no),ASOF)
    assert refused["status"]=="rejected" and refused["rows"]==[]
    assert refused["input_rows"]==refused["error_count"]==len(no)==5962
    assert refused["errors"] and all(e["code"]=="unsupported_listing" for e in refused["errors"])
    assert len(yes)==3427 and len(yes)+len(no)==len(us)+len(il)
    return dict(inventory=counts,fictional_checks=selected,
                all_inventory_fictional=dict(accepted=len(yes),excluded=len(no)))
