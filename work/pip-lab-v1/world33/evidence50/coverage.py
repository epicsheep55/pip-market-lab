"""Offline coverage of retained normalized stock records, with no network or provider imports."""
from collections import Counter, defaultdict
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
WORLD=HERE.parent
ASOF=date(2026,12,30)
DEFAULT={k:WORLD/k/"first" for k in ("dataset","opportunity","execution")}
MARKET={"close","delayed"}
VALUED=MARKET|{"holding","reference"}


def load(raw):
    def unique(pairs):
        data=dict(pairs)
        if len(data)!=len(pairs):
            raise ValueError("duplicate JSON field")
        return data
    def bad(_):
        raise ValueError("invalid number")
    value=json.loads(raw,object_pairs_hook=unique,parse_constant=bad)
    if not isinstance(value,dict):
        raise ValueError("row type")
    return value


def day(value):
    if type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",value):
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def positive(value):
    return type(value) is str and bool(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?",value)) and bool(re.search("[1-9]",value))


def valued(row):
    return (type(row.get("price_kind")) is str and row.get("price_kind") in VALUED and positive(row.get("price"))
            and type(row.get("currency")) is str and bool(re.fullmatch("[A-Z]{3}",row["currency"])))


def raw_counts(rows,meta):
    usable=[r for r in rows if meta["status"] in ("ok","partial") and r.get("source")==meta["source"] and valued(r)]
    market=[r for r in usable if r["price_kind"] in MARKET]
    dates=[day(r.get("asof")) for r in market]
    dated=[v for v in dates if v and v<=ASOF]
    return dict(rows=len(rows),valued=len(usable),market=len(market),dated_market=len(dated),
                older_than_7_days=sum((ASOF-v).days>7 for v in dated),
                holding=sum(r["price_kind"]=="holding" for r in usable),
                reference=sum(r["price_kind"]=="reference" for r in usable),
                investable_verified=0)


def read_source(folder):
    files={}
    for name in ("rows.jsonl","source.json"):
        src=folder/name
        if not src.is_file():
            return [],dict(status="missing",source=None),dict(state="missing",missing=name)
        if src.is_symlink() or src.resolve().parent!=folder.resolve():
            raise ValueError("unexpected input path")
        files[name]=src.read_bytes()
    meta=load(files["source.json"].decode("utf-8-sig"))
    rows=[load(line) for line in files["rows.jsonl"].decode("utf-8-sig").split("\n") if line.strip()]
    if type(meta.get("rows")) is not int or meta["rows"]!=len(rows):
        raise ValueError("source row count mismatch")
    if type(meta.get("source")) is not str or not re.fullmatch(r"[a-z0-9_-]+",meta["source"]):
        raise ValueError("source tag")
    if meta.get("status") not in ("ok","partial","unavailable"):
        raise ValueError("source status")
    proof=dict(state=meta["status"],source=meta["source"],files={k:sha256(v).hexdigest() for k,v in files.items()},
               retrieved_utc=meta.get("retrieved_utc"),asof=meta.get("asof"),
               source_mismatch=sum(row.get("source")!=meta["source"] for row in rows))
    return rows,meta,proof


def age_bin(stamp):
    lag=(ASOF-stamp).days
    return "day0" if not lag else "days1_7" if lag<=7 else "days8_plus"


def grade(rows,issues):
    result=Counter(listings=1,input_rows=len(rows),duplicate_excess=len(rows)-1)
    if issues:
        result["disputed"]=1
        return result
    result["undisputed"]=1
    values=[r for r in rows if valued(r)]
    if not values:
        result["no_valid_price"]=1
        return result
    result["valued"]=1
    latest=max((d for r in values if (d:=day(r.get("asof"))) and d<=ASOF),default=None)
    if latest:
        result["valuation_"+age_bin(latest)]=1
    else:
        result["valuation_without_usable_date"]=1
    market=[r for r in values if r["price_kind"] in MARKET]
    if not market:
        result["nonmarket_only"]=1
        return result
    result["market"]=1
    marks=[day(r.get("asof")) for r in market]
    real=[v for v in marks if v and v<=ASOF]
    if not real:
        result["no_dated_market"]=1
        return result
    result["dated_market"]=1
    result["market_"+age_bin(max(real))]=1
    return result

FIELDS=("input_rows listings duplicate_excess disputed undisputed no_valid_price valued nonmarket_only market "
        "no_dated_market dated_market market_day0 market_days1_7 market_days8_plus "
        "valuation_without_usable_date valuation_day0 valuation_days1_7 valuation_days8_plus").split()


def finish(c):
    stats={k:c[k] for k in FIELDS}
    for keys in (("input_rows","listings","duplicate_excess"),("listings","disputed","undisputed"),
                 ("undisputed","no_valid_price","valued"),("valued","nonmarket_only","market"),
                 ("market","no_dated_market","dated_market"),
                 ("dated_market","market_day0","market_days1_7","market_days8_plus"),
                 ("valued","valuation_without_usable_date","valuation_day0","valuation_days1_7","valuation_days8_plus")):
        if c[keys[0]]!=sum(c[k] for k in keys[1:]):
            raise ValueError("partition failed")
    stats["market_fraction"]=[c["dated_market"],c["listings"]] if c["listings"] else None
    stats["investable_verified"]=0
    return stats


def summarize(directories=None):
    """Input a mapping of source labels to folders, or a list of normalized source folders."""
    sources=DEFAULT if directories is None else directories
    if not isinstance(sources,dict):
        sources={str(i):src for i,src in enumerate(sources)}
    return analyze((name, *read_source(Path(src))) for name,src in sorted(sources.items()))


def analyze(packets):
    idlib=run_path(str(HERE/"controls/identity.py"))
    independent=run_path(str(HERE/"critic/check.py"))["audit"]
    groups=defaultdict(list)
    rows=[]
    proof={}
    for name,data,meta,receipt in packets:
        if name in proof:
            raise ValueError("duplicate source label")
        independent_result=independent(data,meta,ASOF.isoformat())
        raw=raw_counts(data,meta)
        if any(independent_result[k]!=value for k,value in raw.items()):
            raise ValueError("raw independent discrepancy")
        selected=[r for r in data if meta["status"] in ("ok","partial") and r.get("source")==meta["source"]]
        receipt.update(raw=independent_result,eligible_source_rows=len(selected))
        proof[name]=receipt
        rows.extend(selected)
    for row in rows:
        try:
            key=idlib["identity"](row)
        except ValueError:
            continue
        groups[key].append(row)
    conflicts=idlib["issue_keys"](rows)
    identity=idlib["summarize"](rows)
    total=Counter()
    regions={k:Counter() for k in ("US","IL","other")}
    venues=defaultdict(Counter)
    countries=defaultdict(Counter)
    for key,records in groups.items():
        country,venue,symbol=key
        counts=grade(records,conflicts.get(key))
        for counter in (total,regions[country if country in ("US","IL") else "other"],
                        countries[country],venues[(country,venue)]):
            counter.update(counts)
    if (total["listings"]!=identity["listings"] or total["disputed"]!=identity["issue_keys"] or
            total["duplicate_excess"]!=identity["duplicate_rows"] or
            total["input_rows"]+identity["invalid_rows"]!=len(rows)):
        raise ValueError("listing identity mismatch")
    return dict(asof=ASOF.isoformat(),source_files=proof,identity=identity,overall=finish(total),
        regions={k:finish(v) for k,v in regions.items()},
        countries={k:finish(v) for k,v in sorted(countries.items())},
        venue_counts=[dict(country=k[0],venue=k[1],**finish(v)) for k,v in sorted(venues.items())],
        verified_investable=0,investability=None,executable_price=None,profit=None,
        credit_added=0,operational_authority=False)
