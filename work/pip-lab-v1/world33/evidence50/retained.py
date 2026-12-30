"""Descriptive supplement. Validate retained provider files and split the instrument labels."""
from collections import Counter,defaultdict
from hashlib import sha256
from pathlib import Path, PurePosixPath
import json
import re
from runpy import run_path

HERE=Path(__file__).resolve().parent
WORLD=HERE.parent
BASE="09263d0cf703b134974a866a55fac68a90dc7e1cf1d87ac8958adc07803bddfa"


def files(folder,manifest):
    verified,unmapped={},[]
    for name,digest in manifest.items():
        # Resolve only the named alternate locations on these archived receipts.
        if folder==WORLD/"execution/first" and name=="bulk.bin":
            name="twse/diagnostic/bulk.bin"
        if folder==WORLD/"dataset/history" and name in ("../first/rows.jsonl","../first/source.json"):
            directory=folder.parent
            name=name[3:]
        else:
            directory=folder
        relative=PurePosixPath(name)
        if (not re.fullmatch("[0-9a-f]{64}",digest) or relative.is_absolute() or
                ":" in name or "\\" in name or ".." in relative.parts):
            raise ValueError("unsupported evidence digest or path")
        item=directory.joinpath(*relative.parts)
        if not item.is_file():
            unmapped.append(name)
            continue
        if not item.resolve().is_relative_to(directory.resolve()) or item.is_symlink():
            raise ValueError("source scope")
        with item.open("rb") as stream:
            h=sha256()
            for block in iter(lambda:stream.read(65536),b""):
                h.update(block)
        if h.hexdigest()!=digest:
            raise ValueError("provider evidence changed "+name)
        verified[item.relative_to(WORLD).as_posix()]=digest
    return dict(verified=verified,unmapped=sorted(unmapped))


def describe(folder):
    lib=run_path(str(HERE/"coverage.py"))
    idfn=run_path(str(HERE/"controls/identity.py"))["identity"]
    rows,meta,proof=lib["read_source"](folder)
    if proof["state"]=="missing":
        return proof
    groups=defaultdict(list)
    by_venue=Counter()
    for row in rows:
        if meta["status"] not in ("ok","partial") or row.get("source")!=meta["source"]:
            continue
        try:
            key=idfn(row)
        except ValueError:
            continue
        groups[key].append(row)
        by_venue[key[:2]]+=1
    classified=Counter()
    origin=Counter()
    prices_by_kind=defaultdict(Counter)
    by_country=defaultdict(Counter)
    for key,items in groups.items():
        labels={r.get("kind") or "unknown" for r in items}
        label=next(iter(labels)) if len(labels)==1 else "mixed"
        classified[label]+=1
        by_country[key[0]][label]+=1
        kinds={r["price_kind"] for r in items if lib["valued"](r)}
        price_kind=next(iter(kinds)) if len(kinds)==1 else "mixed" if kinds else "none"
        origin[price_kind]+=1
        prices_by_kind[label][price_kind]+=1
    return dict(source=meta["source"],status=meta["status"],listings=len(groups),kind=dict(classified),
                kinds_by_market=dict(by_country),value_types=dict(origin),
                prices_by_kind={k:dict(v) for k,v in prices_by_kind.items()},
                venues=[dict(country=k[0],venue=k[1],rows=v) for k,v in sorted(by_venue.items())],
                hashes=files(folder,meta["hashes"]),normalized=proof["files"])


def collect():
    if sha256((HERE/"Frozen.json").read_bytes()).hexdigest()!=BASE:
        raise ValueError("frozen definitions changed")
    folders=run_path(str(HERE/"coverage.py"))["DEFAULT"]
    primary={name:describe(folder) for name,folder in folders.items()}
    history=describe(WORLD/"dataset/history")
    if any(v["hashes"]["unmapped"] for v in [*primary.values(),history]):
        raise ValueError("incomplete source receipt")
    tw=json.loads((folders["execution"]/"source.json").read_bytes())
    if tw["capture_directory"]!="twse/diagnostic":
        raise ValueError("unrecognized raw file location")
    rows=[json.loads(line) for line in (folders["execution"]/"rows.jsonl").read_bytes().splitlines()]
    if any((r["price"] is not None and
            (r["currency"]!="TWD" or r["price"]!=r["close_reported"] or
             r["price_kind"]!="close" or r["asof"]!="2026-12-30")) for r in rows):
        raise ValueError("Taiwan price source mismatch")
    gaps=Counter("missing_reported_close" if r["close_reported"] is None
                 else "unknown_currency" if r["currency"] is None else "other"
                 for r in rows if r["price"] is None)
    if gaps["other"] or sum(gaps.values())+primary["execution"]["value_types"]["close"]!=len(rows):
        raise ValueError("unaccounted Taiwan denominator")
    return dict(primary=primary,twse_gaps=dict(gaps),
                symbol_overlap=run_path(str(HERE/"controls/overlap.py"))["proof"](),
                historical_only=dict(metadata=history,counts=run_path(str(HERE/"critic/history.py"))["proof"]()))


if __name__=="__main__":
    v=run_path(str(HERE/"verify.py"))
    v["verify"]()
    result=collect()
    if v["wire"](result)!=(HERE/"Retained.json").read_bytes():
        raise ValueError("ancillary evidence changed")
    entries=[*result["primary"].values(),result["historical_only"]["metadata"]]
    print("Matched declared digests",sum(len(e["hashes"]["verified"]) for e in entries))
    print("Distinct declared files",len({p for e in entries for p in e["hashes"]["verified"]}))
