"""PIP-340. Compare the static drilldown data to the retained anonymous source."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
from html.parser import HTMLParser
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
IMPACT = HERE.parents[1] / "steps/impact"
SOURCE = "815a4b5e9fa0ed60862216cc965f99b38c9c84da858949e1c50ac8e323f8a4c1"
CODES = ("buy","sale_route","bridge","pool","safety","no_sale")
BANDS = ("1to2","2to5","unknown")
FLAGS = ("dex","confirmed","source","same_mint","same_pool","covered")


def unique(pairs):
    obj = dict(pairs)
    assert len(pairs) == len(obj), "Duplicate JSON field"
    return obj


def reject(value):
    raise ValueError("Non-finite JSON number")


def load(text):
    return json.loads(text,parse_float=Decimal,object_pairs_hook=unique,parse_constant=reject)


def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()


def project():
    source = (IMPACT/"Rows.json").read_bytes()
    assert sha256(source).hexdigest() == SOURCE, "Observation archive changed"
    markets, result = {}, []
    for i, row in enumerate(load(source)):
        assert row["i"] == i and type(row["principal"]) is int and row["principal"]%10000 == 0
        pair = row["asset"],row["pool"]
        market = markets.setdefault(pair,len(markets)+1)
        known = row["migration_at"] is not None and 0 <= row["at"]-row["migration_at"] <= 90
        verified = pair[0] != pair[1] and known and all(row[k] is True for k in FLAGS)
        eligible = verified and row["migration"] is True and row["rug"] is True
        reason = row["quote_reason"]
        if reason == "impact":
            assert row["impact_kind"] == "above" and row["band"] in BANDS[:2]
            key = (row["side"],row["route_also"],row["exit_skipped"])
            code = {("buy",False,True):"buy",("sale",True,False):"sale_route"}[key]
        else:
            assert row["impact_kind"] == "none" and row["band"] == "unknown"
            code = {"wrong_pool":"pool","bridge":"bridge","safety":"safety","no_sale":"no_sale"}[reason]
        result.append([market,row["principal"]//10000,eligible,code,row["band"]])
    return result


class Script(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.found = self.reading = False
        self.parts = []

    def handle_starttag(self,tag,attrs):
        if ("id","observations") in attrs:
            assert not self.found and tag == "script" and len(attrs) == len(dict(attrs))
            assert dict(attrs).get("type") == "application/json" and "src" not in dict(attrs)
            self.found = self.reading = True

    def handle_data(self,text):
        if self.reading:
            self.parts.append(text)

    def handle_endtag(self,tag):
        if tag=="script":
            self.reading=False


def extract(raw):
    parser=Script()
    parser.feed(raw.decode("utf-8-sig"))
    parser.close()
    assert parser.found and not parser.reading, "Missing or incomplete observations"
    obj=load("".join(parser.parts))
    assert type(obj) is dict and set(obj)=={"rows"} and type(obj["rows"]) is list
    for i,r in enumerate(obj["rows"]):
        assert type(r) is list and len(r)==5, f"Unexpected fields at row {i+1}"
        assert type(r[0]) is int and r[0]>0 and type(r[1]) is int and r[1]>0
        assert type(r[2]) is bool and r[3] in CODES and r[4] in BANDS
    return obj["rows"]


def counts(rows):
    out={}
    for scope,size in product(("all","eligible","excluded"), (None,50,75,82)):
        part=[r for r in rows if (scope=="all" or r[2] is (scope=="eligible"))
              and (size is None or r[1]==size)]
        classes=Counter(r[3] for r in part)
        bands=Counter(r[4] for r in part)
        markets=len({r[0] for r in part})
        pairs=len({tuple(r[:2]) for r in part})
        out[f"{scope}_{size or 'sizes'}"]=dict(rows=len(part),markets=markets,
            market_sizes=pairs,repeats=len(part)-pairs,
            causes={k:classes[k] for k in CODES},bands={k:bands[k] for k in BANDS})
    return out


def compare(expected,raw):
    actual=extract(raw)
    assert len(actual)==len(expected), "Row count changed"
    for i,(a,b) in enumerate(zip(actual,expected),1):
        assert a==b, f"Observation {i} differs from source"
    # Covers every combination of pool, size, eligibility, cause and band, including repeats.
    assert Counter(map(tuple,actual)) == Counter(map(tuple,expected))
    assert counts(expected)==counts(actual)
    return actual


def selftest(ref):
    def html(obj):
        return b'<script type="application/json" id="observations">'+encode(obj)+b'</script>'
    valid=html({"rows":ref})
    compare(ref,valid)
    bad=[valid+valid,valid.replace(b"application/json",b"text/javascript"),html({"rows":ref,"at":0}),
         html({"rows":ref[::-1]}),html({"rows":ref[1:]}),html({"rows":[ref[0]+[0]]+ref[1:]})]
    for n,value in enumerate((2,75,1,"buy","1to2")):
        row=ref[0].copy()
        row[n]=value
        bad.append(html({"rows":[row]+ref[1:]}))
    for raw in bad:
        try:
            compare(ref,raw)
        except (ValueError,AssertionError):
            continue
        raise AssertionError("Undetected synthetic change")
    return len(bad)


def main():
    if not (__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and
            sys.flags.no_site and sys.dont_write_bytecode and sys.argv[1:] in ([],["--prepare"])):
        raise SystemExit("Use Python 3.12 -B -I -S check.py with optional --prepare")
    ref=project()
    report=dict(source=SOURCE,ordered_sha256=sha256(encode({"rows":ref})).hexdigest(),
                observations=len(ref),distinct_combinations=len(set(map(tuple,ref))),
                rejected_mutations=selftest(ref),groups=counts(ref))
    if sys.argv[1:]:
        name="Reference.json"
    else:
        name="Comparison.json"
        raw=(IMPACT/"Breakdown.html").read_bytes()
        compare(ref,raw)
        report.update(html_sha256=sha256(raw).hexdigest(),ordered_rows_agree=True,groups_agree=True)
    data=(json.dumps(report,indent=2,allow_nan=False)+"\n").encode()
    dest=HERE/name
    if not dest.exists() or dest.read_bytes()!=data:
        dest.write_bytes(data)
    assert json.loads(dest.read_bytes())==report
    print(name,sha256(data).hexdigest(),report["ordered_sha256"])
    for group in ("all_sizes","eligible_sizes","all_50","eligible_50"):
        print(group,report["groups"][group])


if __name__=="__main__":
    main()
