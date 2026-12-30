"""Frozen pages as inert data, independent action and result checks. Python 3.12 -B -I -S."""
from collections import Counter
from decimal import Decimal as D
from functools import cache
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import re
from unicodedata import normalize, category


ROOT = Path(__file__).resolve().parents[1] / "release"
PINS = {
    "Stocks": "1907120c35e99aaa3e22f1f6a83ca5e2b635cd56285f3a65dffda6399b900386",
    "Holdings": "c73f637a7cac0a599c2dbb9dd2ccd74abbeb0d2106a269af2e55302bd9ff4280",
    "Participation": "8a7d83910701b153d4ab55fda20f8eb23a76697d44279b625b73715ae11bfcb8",
}
NAMES = dict(US="United States", IL="Israel", TW="Taiwan", ZA="South Africa", FR="France",
             HK="Hong Kong", NL="Netherlands", SG="Singapore", AU="Australia", MX="Mexico",
             CN="China", CH="Switzerland", BR="Brazil", IN="India", GB="United Kingdom",
             JP="Japan", CA="Canada", DE="Germany")


@cache
def frozen(name):
    raw = (ROOT / f"{name}.html").read_bytes()
    assert sha256(raw).hexdigest() == PINS[name], f"Changed snapshot {name}"
    html = raw.decode("utf-8")
    if name != "Participation":
        packet, = re.findall(r'<script id="(?:snapshot|packet)" type="application/json">(.*?)</script>', html, re.S)
        return json.loads(packet)
    defaults = dict(re.findall(r'<input id="(\w+)"[^>]*? value="([^"]*)"', html))
    for key in ("stop", "delay"):
        options = re.search(fr'<select id="{key}">(.*?)</select>', html)[1]
        choices = re.findall(r'<option value="([^"]+)"( selected)?>', options)
        defaults[key] = next((v for v, chosen in choices if chosen), choices[0][0])
    assert defaults == dict(sales="300", pool="10", share="20", principal="50", cap="65",
                            entry="1", collect="2", delay="2", stop="none")
    return defaults


def actions(page, *, pageshow=True):
    """A same-document anchor change never asks for a redraw."""
    if not pageshow:
        return ()
    return {"Stocks": ("capture page", "change #sector", "restore page", "change #page"),
            "Holdings": ("input #q",), "Participation": ("input #delay",)}[page]


def folded(text):
    return " ".join("".join(c for c in normalize("NFKD", text).lower()
                           if category(c)[0] != "M").split())


def stocks(visible=None, region="all"):
    """Visible controls after traversal, plus retained in-memory region on a cached page."""
    v = visible or {}
    rows = frozen("Stocks")["rows"]
    pool = [r for r in rows if region in ("all", r["country"] if r["country"] in ("US", "IL") else "world")]
    # A country absent from the current options cannot be a selected option.
    country = v.get("country") if v.get("country") in {r["country"] for r in pool} else ""
    sector = v.get("sector") if v.get("sector") in {r["sector"] or "\x01" for r in rows} else ""
    kind = v.get("kind") if v.get("kind") in {r["kind"] for r in rows} else ""
    source = v.get("source") if v.get("source") in {s["source"] for s in frozen("Stocks")["sources"]} else ""
    sales = v.get("sales") if v.get("sales") in ("measured", "under", "missing") else ""
    price = v.get("price", "all")
    if price not in ("all", "market", "other", "unpriced", "none", "reference", "holding", "close", "delayed"):
        price = "all"
    q = folded(v.get("search") or "").split()
    groups = Counter()
    for r in pool:
        if country and country != r["country"] or kind and kind != r["kind"]:
            continue
        if sector and sector != (r["sector"] or "\x01"):
            continue
        if price not in ("all", r["group"], r["price_kind"]):
            continue
        sources = [r[k] for k in ("source", "price_source", "sector_source", "revenue_source")]
        if source and source not in sources:
            continue
        if sales:
            revenue = r["revenue_usd"]
            if sales == "missing":
                if not (r["country"] == "US" and r["source"] == "us_directory" and r["kind"] == "common" and revenue is None):
                    continue
            elif revenue is None or (sales == "under" and D(revenue) >= 100_000_000):
                continue
        if q:
            words = [r[k] for k in ("symbol", "name", "country", "sector", "kind", "venue", "isin", "issuer_id")]
            words += [NAMES[r["country"]], {"common": "common stock", "unknown": "unspecified"}.get(r["kind"])]
            searchable = folded(" ".join(filter(None, words + sources)))
            if not all(term in searchable for term in q):
                continue
        groups[r["group"]] += 1
    n = sum(groups.values())
    size = int(v["size"]) if v.get("size") in ("25", "50", "100") else 25
    requested = str(v.get("page", "1"))
    page = int(requested) if re.fullmatch("[0-9]{1,16}", requested) else 1
    if not 1 <= page < 2**53:
        page = 1
    pages = max(1, ceil(n / size))
    page = min(page, pages)
    start, end = ((page - 1) * size + 1 if n else 0), min(page * size, n)
    return (n, groups["market"], groups["other"], groups["unpriced"], page, pages, start, end)


def holdings(visible=None, selection="all"):
    packet = frozen("Holdings")
    v = visible or {}
    country = v.get("country") if v.get("country") in packet["summary"]["by_country"] else ""
    query = (v.get("q") or "").lower().strip()
    n = zero = 0
    for code, obs, gap in packet["rows"]:
        places = {o[2] for o in obs}
        if country and country not in places:
            continue
        if selection not in ("all", *places) and not (
            selection == "dispute" and len(places) > 1 or selection == "both" and gap is not None):
            continue
        if query and query not in (code + " " + " ".join(dict.fromkeys(o[1] for o in obs))).lower():
            continue
        n += 1
        zero += int(gap is not None and D(gap) == 0)
    return n, (1 if n else 0), ceil(n / 18), zero


def participation(visible=None):
    """Independently calculate 12 exact receipts. Visible invalid input suppresses calculation."""
    fields = frozen("Participation") | (visible or {})
    for field in ("sales", "pool", "share", "principal", "entry", "collect", "cap", "delay", "stop"):
        v = fields[field]
        if field == "stop":
            valid = v in ["none", *(str(i) for i in range(1, 13))]
        elif field == "delay":
            valid = v in [str(i) for i in range(13)]
        else:
            valid = isinstance(v, str) and bool(re.fullmatch(r"(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,2})?", v))
            if valid:
                valid = not (field in ("principal", "cap") and D(v) == 0
                             or field in ("entry", "collect") and D(v) >= 100
                             or field in ("pool", "share") and D(v) > 100)
        if not valid:
            return {"invalid": field}
    delay, stop = int(fields["delay"]), 13 if fields["stop"] == "none" else int(fields["stop"])
    sales, group, share, principal, fee, collect, cap = (
        D(fields[k]) for k in ("sales", "pool", "share", "principal", "entry", "collect", "cap"))
    outlay = principal * (1 + fee / 100)
    monthly = sales * group * share / 10000
    # Count eligible months up to each boundary, then difference adjacent totals.
    totals = [min(cap, monthly * max(0, min(i, stop - 1) - delay)) * (1 - collect / 100) for i in range(13)]
    receipts = [b - a for a, b in zip(totals, totals[1:])]
    return dict(month=12, count=sum(x > 0 for x in receipts), cash=totals[-1],
                net=totals[-1] - outlay, last=receipts[-1],
                breakeven=next((m for m, amount in enumerate(totals) if amount >= outlay), None))


def run():
    for page in PINS:
        assert actions(page) and not actions(page, pageshow=False)
    baseline = (11624, 1368, 3517, 6739, 1, 465, 1, 25)
    stock_cases = [
        ("all", {}, baseline),
        ("all", dict(page="9999"), (11624, 1368, 3517, 6739, 465, 465, 11601, 11624)),
        ("all", dict(page="3", country="US", size="100"), (8852, 0, 3517, 5335, 3, 89, 201, 300)),
        ("IL", dict(country="TW", size="50", page="99"), (537, 0, 0, 537, 11, 11, 501, 537)),
        ("world", dict(country="TW", price="market", page="2"), (1368, 1368, 0, 0, 2, 55, 26, 50)),
        ("all", dict(country="IL", search=" BANK  ", page="3"), (7, 0, 0, 7, 1, 1, 1, 7)),
        ("all", dict(country="IL", price="market", page="3"), (0, 0, 0, 0, 1, 1, 0, 0)),
        ("all", dict(sector="Manufacturing", kind="common", size="100", page="14"),
         (1190, 0, 859, 331, 12, 12, 1101, 1190)),
        ("all", dict(source="sec_fsds_2026q3", price="other", page="20"),
         (2915, 0, 2915, 0, 20, 117, 476, 500)),
        ("all", dict(sales="under", order="salesDesc", page="2"), (23, 0, 15, 8, 1, 1, 1, 23)),
        ("all", dict(sales="measured", page="3"), (62, 0, 44, 18, 3, 3, 51, 62)),
        ("all", dict(sales="missing", page="4", size="50"), (3108, 0, 1971, 1137, 4, 63, 151, 200)),
        ("all", dict(sector="\x01"), (6361, 1368, 602, 4391, 1, 255, 1, 25)),
        ("all", dict(size="", price="", country="ZZ", page="bad"), baseline),
    ]
    stock_cases.extend(("all", {"page": page}, baseline) for page in ("", "0", "-1", "1.5", "9007199254740992"))
    for region, controls, want in stock_cases:
        got = stocks(controls, region)
        assert got == want, (region, controls, got, want)
    holding_cases = [
        ("all", {}, (9815, 1, 546, 1358)), ("all", {"country": "ZZ", "page": "78"}, (9815, 1, 546, 1358)),
        ("both", {}, (2063, 1, 115, 1358)), ("dispute", {}, (205, 1, 12, 99)),
        ("all", {"country": "IL"}, (129, 1, 8, 10)), ("both", {"country": "IL"}, (14, 1, 1, 10)),
        ("dispute", {"country": "IL"}, (9, 1, 1, 1)), ("US", {}, (1615, 1, 90, 537)),
        ("US", {"country": "IL"}, (6, 1, 1, 1)), ("IL", {"q": " Bank "}, (5, 1, 1)),
        ("both", {"q": "Bank"}, (133, 1, 8)), ("all", {"q": "no-such-security"}, (0, 0, 0, 0)),
    ]
    for selection, controls, want in holding_cases:
        got = holdings(controls, selection)
        assert got[:len(want)] == want, (selection, controls, got, want)
    money_cases = [
        ({}, 10, "58.80", "8.30", "5.88", 11),
        (dict(delay="0", stop="12"), 11, "63.70", "13.20", "0", 9),
        (dict(delay="2", stop="5"), 2, "11.76", "-38.74", "0", None),
        (dict(sales="600", delay="0", stop="5"), 4, "47.04", "-3.46", "0", None),
        (dict(delay="11"), 1, "5.88", "-44.62", "5.88", None),
        (dict(principal="0.01", cap="0.01", collect="99.99"), 1, "0.000001", "-0.010099", "0", None),
    ]
    money_cases.extend((v, 0, "0", "-50.50", "0", None) for v in
                       (dict(delay="12"), dict(stop="1"), dict(sales="0"), dict(stop="3", delay="2")))
    for controls, n, cash, net, last, breakeven in money_cases:
        got = participation(controls)
        want = dict(month=12, count=n, cash=D(cash), net=D(net), last=D(last), breakeven=breakeven)
        assert got == want, (controls, got, want)
    bad = dict(sales="", principal="0", cap="1.000", pool="101", share="-1",
               entry="100", collect="100", delay="13", stop="0")
    for field, value in bad.items():
        assert participation({field: value}) == {"invalid": field}
    return dict(stocks=len(stock_cases), holdings=len(holding_cases),
                participation=len(money_cases) + len(bad), anchors=len(PINS))


if __name__ == "__main__":
    print("PASS offline expected results", run())
