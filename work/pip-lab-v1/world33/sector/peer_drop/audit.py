"""PIP-534. Exact US issuer associations in the pinned directory, offline only."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

BASE = Path(__file__).resolve().parents[2] / "dataset" / "first"
PINS = {
    "source.json": "02262e9fd2b79f35ee3f35948a0ed4a531733a353d5e1dc9c949b3224cac90c9",
    "rows.jsonl": "98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2",
}
STOCK = {"common", "adr", "reit"}
NONSTOCK = re.compile(
    r"\b(?:funds?|ETF|ETN|ETP|NextShares|warrants?|units?|rights?|bonds?|notes?|"
    r"debentures?|preferred|exchange[- ]traded|closed[- ]end|open[- ]end)\b", re.I)


def _read(name):
    body = (BASE / name).read_bytes()
    if sha256(body).hexdigest() != PINS[name]:
        raise ValueError("directory input changed")
    return body.decode("utf-8")


def _candidate(row):
    if row["kind"] not in STOCK:
        return False
    # Only examine the explicit security descriptor after the issuer text.
    _, sep, descriptor = row["name"].rpartition(" - ")
    return (row["etf_flag"] == row["nextshares"] == "N" and sep != ""
            and bool(descriptor) and NONSTOCK.search(descriptor) is None)


def run():
    if not __debug__:
        raise RuntimeError("checks require assertions")
    meta = json.loads(_read("source.json"))
    assert meta["hashes"]["rows.jsonl"] == PINS["rows.jsonl"]
    listings, sec_lines, raw_refs = {}, set(), set()
    stock_ids, held_ids = defaultdict(list), defaultdict(list)
    kinds, held, linked, unknown, unmatched = (Counter() for _ in range(5))
    screened_out = 0
    for line in _read("rows.jsonl").splitlines():
        row = json.loads(line)
        source, venue, symbol, issuer = (row[f] for f in ("source", "venue", "symbol", "issuer_id"))
        assert source == "us_directory" and row["country"] == "US" and venue and symbol
        listing = source, venue, symbol
        ref = row["provider"], row["line"]
        if listing in listings or ref in raw_refs:
            raise ValueError("ambiguous listing or repeated source line")
        listings[listing] = issuer
        raw_refs.add(ref)
        sec = row["sec_line"]
        if issuer is not None:
            assert re.fullmatch(r"sec:cik:[0-9]{10}", issuer) and int(issuer[8:]) > 0
            assert type(sec) is int and sec not in sec_lines
            sec_lines.add(sec)
        else:
            assert sec is None
        kind = row["kind"]
        kinds[kind] += 1
        if not _candidate(row):
            held[kind] += 1
            screened_out += int(kind in STOCK)
            if issuer is not None:
                held_ids[issuer].append(kind)
            continue
        assert venue == "XNAS" and ref[0] == "nasdaq" and row["sector"] is None
        if issuer is None:
            unknown[kind] += 1
            unmatched[row["subtype"]] += 1
        else:
            linked[kind] += 1
            stock_ids[issuer].append((*listing, issuer))
    assert len(listings) == meta["rows"] == 8852 and kinds == meta["counts"]["kind"]
    assert len(sec_lines) == 7404 and screened_out == 0
    assert sum(held.values()) + sum(linked.values()) + sum(unknown.values()) == len(listings)
    multiple = sorted(sorted(k[2] for k in v) for v in stock_ids.values() if len(v)>1)
    sizes = Counter(str(len(v)) for v in stock_ids.values())
    overlap = stock_ids.keys() & held_ids.keys()
    shared = Counter(kind for issuer in overlap for kind in held_ids[issuer])
    assert sizes == {"1": 3197, "2": 15, "3": 1} and len(stock_ids) == 3213
    assert len(overlap) == 487 and sum(shared.values()) == 786 and not shared["fund"]
    assert sum(linked.values()) == 3230 and sum(unknown.values()) == 129
    return dict(rows=len(listings), stock=sum(linked.values())+sum(unknown.values()),
                matched=sum(linked.values()), unmatched=sum(unknown.values()), issuers=len(stock_ids),
                matched_kind=dict(linked), unmatched_kind=dict(unknown), unmatched_subtype=dict(unmatched),
                multiplicity=dict(sizes), multiple_symbols=multiple, conflicting_listings=0,
                excluded_kind=dict(held), extra_descriptor_exclusions=screened_out,
                shared_issuers=len(overlap), excluded_on_shared_issuers=dict(shared), pins=PINS.copy())


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
