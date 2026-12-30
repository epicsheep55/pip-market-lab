"""Read-only replay of the predeclared one-page-per-MIC study."""
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path
import re

REGIONS = Path(__file__).resolve().parents[1]
FIRST = REGIONS / "first"
EVIDENCE = FIRST / "evidence"
PLAN_SHA = "287a79a86274e2b07e9abde77355bbdc67c3a7f27546141985f3228edff1cbfc"
RECEIPT_SHA = "69e1cf8e075fb7182c83da9e8059414e6b0dbc0ac21d8f0a6c8cdba4ee6989fc"
SOURCE = "openfigi_regions"


def reject(_):
    raise AssertionError("Unexpected fractional or nonfinite number")


def unique(pairs):
    item = dict(pairs)
    assert len(item) == len(pairs), "Duplicate key"
    return item


def read(body):
    return json.loads(body.decode("utf-8"), object_pairs_hook=unique,
                      parse_constant=reject, parse_float=reject)


def plan():
    body = (REGIONS / "Plan.md").read_bytes()
    assert sha256(body).hexdigest() == PLAN_SHA
    # Read the precommitted table independently of the collector.
    entries = re.findall(r"^\| ([A-Z]{4}) \| ([A-Z]{2}) \| ([A-Z]{2}(?: or [A-Z]{2})?) \|$",
                         body.decode(), flags=re.M)
    scope = {mic: (country, set(codes.split(" or "))) for mic, country, codes in entries}
    assert len(scope) == len(entries) == len({c for c, _ in scope.values()}) == 16
    assert "XMCE" not in scope and list(scope)[-1] == "XSWX"
    return scope


def check_digit(value):
    if type(value) is not str or not re.fullmatch(r"BBG[B-DF-HJ-NP-TV-Z0-9]{8}[0-9]", value):
        return False
    total = int(value[-1])
    for pos, char in enumerate(value[:-1], 1):
        product = int(char, 36) * (2 if pos % 2 == 0 else 1)
        total += product // 10 + product % 10
    return total % 10 == 0


def reason(r, mic, codes):
    if r.get("micCode", mic) != mic or type(r.get("exchCode")) is not str or r["exchCode"] not in codes:
        return "wrong_exchange"
    if (r.get("marketSector"), r.get("securityType"), r.get("securityType2")) != (
            "Equity", "Common Stock", "Common Stock"):
        return "wrong_type"
    ids = tuple(r.get(k) for k in ("figi", "compositeFIGI", "shareClassFIGI"))
    if not all(map(check_digit, ids)):
        return "invalid_identifier"
    if len(set(ids)) < 3:
        return "ambiguous_hierarchy"
    for k, width in (("name", 256), ("ticker", 64)):
        if (type(r.get(k)) is not str or not 1 <= len(r[k]) <= width
                or r[k] != r[k].strip() or not r[k].isprintable()):
            return "invalid_" + k
    return None


def normalized(r, mic, country):
    return dict(source=SOURCE, venue=mic, country=country, symbol=r["ticker"], kind="common",
                name=r["name"], figi=r["figi"], shareclass_figi=r["shareClassFIGI"],
                composite_figi=r["compositeFIGI"], exch_code=r["exchCode"],
                price_kind="none", price=None, currency=None, asof=None, prior=None,
                prior_asof=None, volume=None, dual_listed=None, sector=None, issuer_id=None, isin=None)


def utc(text):
    t = datetime.fromisoformat(text)
    assert t.utcoffset() == timedelta(0)
    return t


def timeline(receipt, scope):
    assert receipt["source"] == SOURCE and receipt["plan_sha256"] == PLAN_SHA
    assert receipt["venues"] == list(scope)
    calls = receipt["calls"]
    assert [c["mic"] for c in calls] == list(scope) and receipt["stop"] == "end"
    previous, last = None, utc(receipt["started_utc"])
    gaps = []
    for c in calls:
        assert c["query"] == dict(micCode=c["mic"], marketSecDes="Equity",
                                  securityType="Common Stock", includeUnlistedEquities=False)
        assert c["query"]["includeUnlistedEquities"] is False and "stop" not in c
        assert last <= utc(c["sent_utc"]) <= utc(c["received_utc"])
        last = utc(c["received_utc"])
        start, end = c["sent_ms"], c["received_ms"]
        assert type(start) is type(end) is int and 0 <= start <= end <= 360_000
        if previous is not None:
            gaps.append(start - previous)
        previous = end
        assert type(c["bytes"]) is int and 0 < c["bytes"] <= 262_144
        assert re.fullmatch("[0-9a-f]{64}", c["response_sha256"])
    assert last <= utc(receipt["retrieved_utc"])
    assert len(gaps) == 15 and min(gaps) >= 13_000
    return gaps


def projection(c):
    assert c["file"] == c["mic"] + ".json"
    raw = (EVIDENCE / c["file"]).read_bytes()
    assert sha256(raw).hexdigest() == c["stored_sha256"]
    page = read(raw)
    assert set(page) == {"data", "total", "more"}
    assert type(page["data"]) is list and len(page["data"]) == c["records"] <= 100
    assert type(page["total"]) is int and len(page["data"]) <= page["total"] == c["total"]
    assert type(page["more"]) is bool and page["more"] is c["more"]
    ids = [item["figi"] for item in page["data"]]
    assert ids == sorted(ids)
    return page["data"]


def overlap(rows, column):
    groups = defaultdict(set)
    for row in rows:
        groups[row[column]].add(row["venue"])
    return dict(distinct=len(groups), repeated_across_venues=sum(len(s) > 1 for s in groups.values()),
                by_venues={str(n): count for n, count in sorted(Counter(map(len, groups.values())).items())})


def select(scope, pages):
    exclusions = {mic: Counter() for mic in pages}
    candidates = defaultdict(list)
    expected = {}
    for mic, records in pages.items():
        country, codes = scope[mic]
        for r in records:
            why = reason(r, mic, codes)
            if why:
                exclusions[mic][why] += 1
            else:
                candidates[r["figi"]].append(normalized(r, mic, country))
    for code, choices in candidates.items():
        if len(choices) == 1:
            expected[choices[0]["venue"], code] = choices[0]
        else:
            for choice in choices:
                exclusions[choice["venue"]]["repeated_figi"] += 1
    return expected, exclusions


def identity_tests(pages, rows):
    raw = [r for page in pages.values() for r in page]
    # Check even the raw records that failed the exchange-code gate.
    assert all((r["marketSector"], r["securityType"], r["securityType2"]) ==
               ("Equity", "Common Stock", "Common Stock") for r in raw)
    assert all(check_digit(r[k]) for r in raw for k in ("figi","shareClassFIGI","compositeFIGI"))
    self_parent = [r for r in raw if r["figi"] == r["compositeFIGI"]]
    composite_links = {(r["composite_figi"], r["shareclass_figi"]) for r in rows}
    retained = {r["figi"] for r in rows}
    assert all(r["figi"] not in retained for r in self_parent)
    included = sum((r["figi"],r["shareClassFIGI"]) in composite_links for r in self_parent)
    # Ticker-based linking fails in both directions on these real pages.
    keys = defaultdict(set)
    for r in rows:
        keys[r["venue"],r["symbol"]].add(r["shareclass_figi"])
    assert len(keys["XLON","TRI"] | keys["XPAR","TRI"]) == 2
    assert len(keys["XLON","TRI"]) == len(keys["XPAR","TRI"]) == 1
    assert len(keys["XPAR","EL"] & keys["XETR","ESL"]) == 1
    return dict(checked_figi_fields=3*len(raw), self_composites=len(self_parent),
                self_with_kept_child=included,
                excluded_codes=dict(sorted(Counter(r["exchCode"] for r in raw if r["figi"] not in retained).items())),
                punctuation_counts=dict(sorted(Counter(ch for r in rows for ch in r["symbol"]
                                                       if not ch.isalnum()).items())))


def challenges(scope, pages, receipt):
    """Adverse changes stay in memory. No mutations enter coverage totals."""
    good = next(r for r in pages["XLON"] if r["ticker"] == "UU/" and r["exchCode"] == "LN")
    assert reason(good, "XLON", scope["XLON"][1]) is None
    wrong = [
        ({"micCode":"XTKS"}, "wrong_exchange"),
        ({"exchCode":"E1", "securityType":"Bond"}, "wrong_exchange"),
        ({"marketSector":"Government"}, "wrong_type"),
        ({"securityType":"Common Stock "}, "wrong_type"),
        ({"securityType2":None}, "wrong_type"),
        ({"figi":good["figi"][:-1]+str((int(good["figi"][-1])+1) % 10)}, "invalid_identifier"),
        ({"shareClassFIGI":None}, "invalid_identifier"),
        ({"compositeFIGI":good["figi"]}, "ambiguous_hierarchy"),
        ({"shareClassFIGI":good["compositeFIGI"]}, "ambiguous_hierarchy"),
        ({"ticker":" UU/"}, "invalid_ticker"),
        ({"name":""}, "invalid_name"),
    ]
    for changes, label in wrong:
        row = good | changes
        assert reason(row, "XLON", scope["XLON"][1]) == label
        accepted, _ = select(scope, {"XLON":[good, row]})
        assert len(accepted) == 1
    # A second accepted ID copy excludes both. Same ticker under distinct valid IDs survives.
    other = next(r for r in pages["XLON"] if r["ticker"] == "WG/" and r["exchCode"] == "LN")
    accepted, refused = select(scope, {"XLON":[good, good.copy()]})
    assert not accepted and refused["XLON"] == {"repeated_figi":2}
    accepted, _ = select(scope, {"XLON":[good, other | {"ticker":"UU/"}]})
    assert len(accepted) == 2
    for changes in ({"sent_ms":receipt["calls"][0]["received_ms"]+12_999},
                    {"query":receipt["calls"][1]["query"] | {"start":"not_a_first_page"}}):
        calls = list(receipt["calls"])
        calls[1] = calls[1] | changes
        try:
            timeline(receipt | {"calls":calls}, scope)
        except AssertionError:
            continue
        raise AssertionError("Altered timing or pagination accepted")
    return len(wrong) + 4


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    scope = plan()
    raw = (EVIDENCE / "receipt.json").read_bytes()
    assert sha256(raw).hexdigest() == RECEIPT_SHA
    manifest = read(raw)
    gaps = timeline(manifest, scope)
    assert {p.name for p in EVIDENCE.glob("*.json")} == {"receipt.json"} | {m+".json" for m in scope}
    pages = {c["mic"]: projection(c) for c in manifest["calls"]}
    expected, reasons = select(scope, pages)
    exclusions = sum(reasons.values(), Counter())
    kept = Counter(mic for mic, _ in expected)
    counts = {mic:[len(records), kept[mic]] for mic, records in pages.items()}
    payload = (FIRST / "rows.jsonl").read_bytes()
    rows = [read(line) for line in payload.splitlines()]
    assert len(rows) == len(expected)
    assert {(r["venue"], r["figi"]): r for r in rows} == expected
    summary = read((FIRST / "source.json").read_bytes())
    assert summary["rows"] == len(rows) and summary["source"] == SOURCE and summary["asof"] is None
    assert all(summary[k] == manifest[k] for k in ("started_utc","retrieved_utc","stop","plan_sha256"))
    assert summary["status"] == "partial" and summary["sources"][0] == "https://api.openfigi.com/v3/filter"
    assert summary["calls"] == summary["pages"] == len(scope)
    assert summary["observed_records"] == sum(map(len, pages.values()))
    assert set(summary["venues"]) == set(scope)
    assert summary["hashes"]["rows.jsonl"] == sha256(payload).hexdigest()
    assert summary["hashes"]["evidence/receipt.json"] == sha256(raw).hexdigest()
    for c in manifest["calls"]:
        mic = c["mic"]
        venue = summary["venues"][mic]
        assert venue["status"] == "first_page"
        assert (venue["country"], set(venue["expected_codes"])) == scope[mic]
        assert [venue["observed_records"], venue["rows"]] == counts[mic]
        assert venue["excluded"] == dict(reasons[mic])
        assert venue["more"] is c["more"] and venue["reported_total"] == c["total"]
        assert summary["hashes"]["evidence/"+c["file"]] == c["stored_sha256"]
    assert sum(n for n, _ in counts.values()) == len(rows) + sum(exclusions.values())
    symbols = [r["symbol"] for r in rows]
    share_classes = defaultdict(set)
    for r in rows:
        share_classes[r["symbol"]].add(r["shareclass_figi"])
    assert len(rows) == 829 and len(kept) == 15 and not pages["XMIL"]
    assert exclusions == {"wrong_exchange":98}
    assert len({r["figi"] for r in rows}) == len({r["composite_figi"] for r in rows}) == 829
    assert len({r["shareclass_figi"] for r in rows}) == 820
    return dict(venues=len(counts), represented=len(kept), records=sum(n for n, _ in counts.values()),
                rows=len(rows), raw_kept=counts, exclusions=dict(exclusions),
                min_gap_ms=min(gaps), elapsed_ms=manifest["calls"][-1]["received_ms"],
                at_rounding_boundary=sum(g==13_000 for g in gaps), identity=identity_tests(pages, rows),
                extra_pages_available=sum(c["more"] for c in manifest["calls"]),
                mutations=challenges(scope, pages, manifest),
                symbols_multiple_classes=sum(len(s)>1 for s in share_classes.values()),
                leading_zero=sum(s.startswith("0") for s in symbols),
                punctuation=sum(not s.isalnum() for s in symbols),
                codes=dict(sorted(Counter(r["exch_code"] for r in rows).items())),
                distinct_venue_symbols=len({(r["venue"], r["symbol"]) for r in rows}),
                overlaps={k: overlap(rows, k) for k in ("figi","composite_figi","shareclass_figi","symbol")})


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
