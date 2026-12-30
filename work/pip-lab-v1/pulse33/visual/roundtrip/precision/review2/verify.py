"""Read the fixed second Pulse review plus its historical market and job receipts only."""
from collections import Counter
from datetime import datetime
from decimal import Decimal as D, ROUND_CEILING
from hashlib import sha256
from html import unescape
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[4]
OP = ROOT / "operator"
P = OP / "paper"
HASH = "6982ecd62e4821b1db129004b6381bede07b5f3dbc5e85e4c9b90eb5130f0d44"
CORE = set("AAPL ABAT ALMU AMD AMST AMZN ESLT GOOG GOOGL LGHL MSFT NICE NVDA ONCY QNME RAVE TSEM TULP".split())
HELD = {"TEVA", "SPY", "VNQ"}
SECOND = 10**9


def stamp(s):
    part, _, fraction = s.removesuffix("Z").partition(".")
    return int(datetime.fromisoformat(part + "+00:00").timestamp()) * SECOND + int(fraction.ljust(9, "0"))


def read(path, digest=None):
    blob = path.read_bytes()
    if digest:
        assert sha256(blob).hexdigest() == digest, path.name
    return json.loads(blob)


def plain(s):
    return " ".join(unescape(re.sub(r"<[^>]*>", " ", s)).split())


def quote(d, symbol):
    row = d["quote_page"]["quotes"][symbol]
    age = stamp(d["quote_seen"]) - stamp(row["t"])
    a, b = map(lambda x: D(str(row[x])), ("ap", "bp"))
    assert 0 < b <= a and age >= 0 and min(row["as"], row["bs"]) >= 1
    assert row["ax"] == row["bx"] == "V" and row["c"] == ["R"]
    if symbol not in HELD:
        assert row["z"] == "C"
    return age, a, b, (a-b)*20000/(a+b)


def run():
    raw = (OP / "review2/Pulse.html").read_bytes()
    assert sha256(raw).hexdigest() == HASH
    html = raw.decode("utf8")
    data = json.loads(re.search('id="package">(.*?)</script>', html, re.S)[1])
    text = plain(html.split('<script')[0])
    tables = [[[plain(x) for x in re.findall('<td[^>]*>(.*?)</td>', tr, re.S)]
               for tr in re.findall('<tr[^>]*>(.*?)</tr>', tbody, re.S)]
              for tbody in re.findall('<tbody[^>]*>(.*?)</tbody>', html, re.S)]
    sel = read(P / "Selection.json")
    entry = read(P / "Entry.json", sel["observation_sha256"])
    result = read(P / "contrast/Result.json")
    later = read(P / "contrast/Observed.json", result["input_sha256"])
    kinds = read(ROOT / "dataset/app_types/Classification.json")
    ranking = read(P / "AppMovers.json", kinds["source_sha256"])
    check = read(OP / "NineCheck.json")
    batch = read(OP / "Nine.json", check["receipt_sha256"])
    for receipt in (sel, entry, result, later, ranking, kinds, check, batch, *batch["jobs"]):
        assert receipt["research_only"] is True and receipt["orders"] == 0
    for d, minute in [(entry, "17:38"), (later, "17:40")]:
        assert d["quote_seen"].startswith("2026-12-30T"+minute)
        assert d["is_open"] and d["feed"] == "iex" and d["currency"] == "USD"
        assert set(d["symbols"]) == set(d["quote_page"]["quotes"])
    assert set(entry["symbols"]) == CORE | HELD
    assert entry["news_page"] == later["news_page"] and not entry["news_page"]["more"]
    articles = entry["news_page"]["news"]
    assert len(articles) == len({v["id"] for v in articles}) == 8
    tags = Counter(s for article in articles for s in article["symbols"])
    assert tags == Counter(AAPL=2, MSFT=2, AMZN=1, GOOG=1, NVDA=1, ONCY=1)
    opening = stamp("2026-12-30T14:30:00Z")
    for article in articles:
        assert article["source"] == "fiscal.ai"
        assert stamp(later["quote_seen"])-86400*SECOND <= stamp(article["created_at"]) <= stamp(article["updated_at"]) <= stamp(entry["news_seen"])
    assert [v["symbols"] for v in articles if stamp(v["created_at"]) >= opening] == [["MSFT"]]
    reasons = {"passes screen":"Pass", "instrument under review":"Listing review", "old":"Older than 90 s",
               "over 5 seconds":"Older than 5 s", "over 25 bp":"Wide gap"}
    rows, passed = {}, []
    for row in sel["rows"]:
        s = row["symbol"]
        age, a, b, spread = quote(entry, s)
        reason = ("instrument under review" if s in HELD else "old" if age > 90*SECOND else
                  "over 5 seconds" if age > 5*SECOND else "over 25 bp" if spread > 25 else "passes screen")
        assert row["reason"] == reason and row["age_ms"] == age//10**6
        if reason == "passes screen":
            passed.append((spread, s))
        fields = ["—"]*3 if s in HELD or age > 90*SECOND else [f"\u0024{b}", f"\u0024{a}", f"{spread:.2f}"]
        rows[s] = [s, reasons[reason], f"{D(age//10**6)/1000:,.3f}", *fields, str(tags[s])]
    ordered = [s for gap, s in sorted(passed)]
    assert ordered == sel["passed"] == ["AAPL", "NVDA", "AMZN", "GOOGL", "MSFT"]
    assert [rows[s] for s in ordered + sorted((CORE|HELD)-set(ordered))] in tables
    tagged = [s for s in ordered if tags[s]]
    assert len(tagged) == 4 and tagged[0] == ordered[0] == "AAPL"
    assert sel["picks"] == {"all":"AAPL", "tagged":"AAPL"}
    ask = quote(entry, "AAPL")[1]
    for rate in (D(".0005"), D(".002")):
        target = (ask*(1+rate)/(1-rate)).quantize(D(".01"), rounding=ROUND_CEILING)
        assert f"Break even · {rate:.2%} per side \u0024{target} Minimum whole-cent bid" in text
    assert ranking["asof_utc"] == result["leader_time"] == kinds["screen_utc"]
    assert ranking["asof_utc"].startswith("2026-12-30T17:34")
    movers = set()
    for side in ("gainers", "losers"):
        selected = []
        for r, k in zip(ranking[side], kinds[side]["rows"], strict=True):
            assert r["symbol"] == k["symbol"]
            if k["kind"] in {"ADS","common","ordinary"}:
                selected.append((r, k["financial_status"]))
        board = []
        for (r, flag), observed in zip(selected[:5], later["movers"][side], strict=True):
            s = r["symbol"]
            assert all(observed[key] == val for key, val in r.items()) and observed["status"] == flag
            movers.add(s)
            board.append([s+(" *" if flag == "D" else ""), "\u0024"+r["price"], f"{D(r['percent_change']):+.2f}%", f"{quote(later,s)[3]/100:.2f}%"])
        assert board in tables
    assert len(movers) == 10 and movers.isdisjoint(CORE|HELD|set(tags))
    assert set(later["symbols"]) == CORE|HELD|movers
    assert {r["symbol"] for r in result["rows"]} == CORE|movers
    for s in CORE|movers:
        age,a,b,gap = quote(later,s)
        r = next(x for x in result["rows"] if x["symbol"] == s)
        assert r["age_ns"] == age and D(r["spread_bps"]) == round(gap,4)
        assert r["usable"] == (age <= 5*SECOND and gap <= 25)
    assert [s for s in movers if quote(later,s)[0] <= 5*SECOND] == ["CYCU"]
    assert min(quote(later,s)[3] for s in movers) > 25
    assert sum(quote(later,s)[0]<=5*SECOND and quote(later,s)[3]<=25 for s in CORE) == 4
    _,a,b,_ = quote(later,"CYCU")
    assert f"Cycurion showed a \u0024{a} ask and a \u0024{b} bid. Paying the ask and selling immediately at the bid would cost {(a-b)/a:.2%}" in text
    for phrase in ["5 / 18 passed IEX · 17:38 UTC", "0 / 10 stocks IEX · 17:40 UTC", "With a news tag 4 / 5",
                   "Later price pending", "No outcome is available until the second predeclared check.",
                   "Only one of those ten quotes was under five seconds old.", "All ten gaps exceeded 0.25%.",
                   "Four of the 18 comparison stocks passed", "No article was tagged to the ten movers",
                   "AAPL 2 MSFT 2 AMZN 1 GOOG 1 NVDA 1 ONCY 1"]:
        assert phrase in text, phrase
    labels = {"stocks": "US sectors", "crypto":"Crypto rotation", "property":"Property fund",
              "combined":"One shared budget", "spot":"Crypto quotes", "capacity":"Crypto size limits",
              "small":"Fractional shares", "bills":"Treasury rates", "depth":"Crypto book depth"}
    jobs = batch["jobs"]
    assert len(jobs) == len({r["pid"] for r in jobs}) == len(data["jobs"]) == 9
    assert set(labels) == {r["name"] for r in jobs}
    assert data["batch_date"] == batch["end"][:19] == "2026-12-30T17:35:33"
    overlap = min(r["finished_ns"] for r in jobs) - max(r["began_ns"] for r in jobs)
    assert overlap == check["clocks"]["common_ns"] == 53265300
    assert data["overlap"] == batch["simultaneous_window_ms"] == round(overlap/1e6,3)
    for r, pair in zip(jobs,data["jobs"],strict=True):
        assert r["reference_equal"] and pair == [labels[r["name"]], r["wall_ms"]]
        assert round((r["finished_ns"]-r["began_ns"])/1e6,3) == r["wall_ms"]
        path = (ROOT / r["folder"] / "Result.json").resolve()
        assert path.is_relative_to(ROOT)
        obj = read(path,r["reference_sha256"])
        normalized = json.dumps(obj, sort_keys=True, separators=(",",":"), allow_nan=False).encode()
        assert sha256(normalized).hexdigest() == r["normalized_result_sha256"]
    assert 'id="workers">8 <small>matched' in html and "txt($('workers'),String(data.jobs.length)" in html
    return "21/21 quotes, 5/18 passed, 4 tagged, Apple twice. 0/10 movers, 4/18 comparisons. 9 matches, 53.2653 ms. Fallback shows 8."


if __name__ == "__main__":
    print(run())
