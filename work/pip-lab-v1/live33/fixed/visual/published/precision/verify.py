"""Compare the published reports with the closed drafts and sealed public records, read only."""
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
CLOSED = HERE.parents[1] / "closed"
OP = HERE.parents[2] / "operator"
OUT = HERE.parents[6] / "outputs/Pip-Strategies"
PUBLICATION = {
    "PriceComparison.html": "ecd577f270d913d84a6687a34618d4c92f6f980f3489ecc0bea77f6102bb12c1",
    "EightDollars.html": "8e6eaa9473e1828367a8c861a04ede8404f486955678ef4f704dc919b3ec805e",
    "Roadmap.html": "92ee818dc74727be8464cff665deb439947dc8126ef0d1ee23acb02262117b0e",
}
CHANGES = {
    "PriceComparison.html": (
        "e57f51712b632ee89664d9fb0b0a5b8fda85109f5889ae78725456d02895819d",
        "Two exceeded the price impact limit. One route was refused and one used the wrong pool. One check has no specific reason on record.",
        "Two exceeded the 1% price impact limit. One failed the route check and one failed the pool check. One check had no specific reason on record."),
    "EightDollars.html": (
        "279f423d6c263c75206dec97c28efe7d77e4654ba382e306e2035c026073197b",
        "Both examples use 5% of the assumed equity under the balance plan.",
        "At 5%, the $10 reference and the $8 balance plan need different order sizes."),
}


def pinned(path, digest):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError(path.name)
    return raw


def text(html):
    return " ".join(unescape(re.sub("<[^>]*>", " ", html)).split())


def check():
    seals = json.loads(pinned(OP / "study/Seals.json", "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"))
    data = {k: json.loads(pinned(OP / "study/one" / k, d)) for k, d in seals.items()}
    review = json.loads(pinned(OP.parent / "evidence50/closed/Reviewed.json", "b10e511342043274b8a75dea1d08084f94f5b2880621bda1c5e5e4a77a084062"))
    reg, obs, details = [data[k+".json"] for k in ("Research", "Observations", "Detail")]
    assert review["sha256"] == seals["Observations.json"]
    assert obs["cycles"] == [c for i in (1, 2, 3) for c in data[f"Round{i}.json"]["cycles"]]
    assert Counter(s["health"]["state"] for s in details["screens"]) == {"partial": 12}
    rows = [r for c in obs["cycles"] for r in c["rows"]]
    assert len(rows) == 36 and len({r["coin"] for r in rows}) == 8
    assert Counter(d["reason"] for d in details["diagnostics"]) == {"repeat":28, "safety_refused":3, "assigned":5}
    attempts = [r["attempt"] for r in rows if r["attempt"]]
    assert Counter(a["method"] for a in attempts) == {"order":4, "build":1}
    assert [a["event"] for a in attempts] == ["entry_refused"] * 5
    assert Counter(a["reason"] for a in attempts) == {"entry_impact":2,"entry_response":1,
                                                    "entry_wrong_pool":1,"entry_route_refused":1}
    # Scan 4, slot 3 was the third entry check. The fifth stopped for impact.
    assert attempts[2]["reason"] == "entry_response" and attempts[4]["reason"] == "entry_impact"
    assert obs["cycles"][3]["rows"][2]["attempt"] == attempts[2]
    assert Counter(d["kind"] for d in details["requests"]) == {"entry":5, "price":4}
    assert details["authorization"] is False and review["verified_trades"] == review["credit_added"] == 0
    assert review["market"] == [1, 4] and review["fresh_sales"] == [0, 100]
    trial = json.loads(pinned(OP / "trial02.json", reg["trial"]))
    assert b"MAX_SLIPPAGE_PCT = 1.0" in pinned(OP / "trial02/core/models.py", trial["core/models.py"])
    assert b"return side+'_response'" in pinned(OP / "study/release.py", reg["code"])
    ref, bal = reg["profile"], reg["synthetic_sizing"]
    assert (ref["risk_mode"], bal["risk_mode"]) == ("fixed", "balance_no_pause")
    assert (ref["equity"], bal["equity"]) == (10, 8) and [x["equity"] * 5 for x in (ref, bal)] == [50, 40]
    assert all(x["reference_only"] and not x["connected"] and not x["authorized"] for x in (ref, bal))
    pages = {name:pinned(OUT / name, d).decode().replace("\r\n", "\n") for name, d in PUBLICATION.items()}
    for name, (digest, old, new) in CHANGES.items():
        draft = pinned(CLOSED / name, digest).decode().replace("\r\n", "\n")
        assert draft.count(old) == 1 and pages[name] == draft.replace(old, new), name
        assert new in text(pages[name]) and '<time datetime="2026-12-30">30 Dec 2026</time>' in pages[name]
        assert all('href="'+other+'"' in pages[name] for other in pages if other != name)
    price, eight, roadmap = pages.values()
    times = [datetime.fromtimestamp(t // 1000000, UTC) for t in
             (obs["cycles"][0]["screen_us"], obs["cycles"][-1]["review_us"])]
    assert all(t.date().isoformat() == "2026-12-30" for t in times)
    assert "–".join(t.strftime("%H:%M:%S") for t in times)+" UTC" in price
    assert "No round tested both methods at the same amount." in price and "No reverse quote was requested." in price
    for i, block in enumerate(re.findall(r'<section data-round="\d".*?</section>', price, re.S), 1):
        cells = re.findall(r'<td data-arm="(.)" data-amount="(\d+)">(.*?)</td>', block, re.S)
        groups = review["rounds"][i-1]["groups"]
        for (arm, amount, html), g in zip(cells, groups, strict=True):
            n = g["assigned"]
            assert (arm, int(amount)) == (g["arm"], g["amount"])
            assert g["availability"] == ([0, n] if n else None)
            assert text(html) == (f"0/{n} 0 fresh at follow-up {n} failed · 0 late · 0 missing Buy refused {n}"
                                  if n else "No assignments")
            assert not n or not any(z["assigned"] and z["amount"] == g["amount"] and z["arm"] != arm for z in groups)
    assert price.count("data-round=") == 3 and price.count("data-arm=") == 10
    assert all(x in text(eight) for x in ("$10 assumed × 5% 50¢", "$8 equity × 5% 40¢",
               "Earlier · 12 watch-only scans", "Closed · 12 reference screens", "Separate $8 pilot · Not started"))
    assert all('href="'+name+'"' in roadmap for name in CHANGES)
    summary = re.search(r'<div class="readout".*?</div></div>', roadmap, re.S)[0]
    assert "30 Dec · 5 entry checks · 0 price pairs" in text(summary)
    assert all('href="'+name+'"' in summary for name in CHANGES)
    model = json.JSONDecoder().raw_decode(roadmap.split("const model=", 1)[1])[0]
    for idx, field in ((0, "market"), (3, "fresh_sales")):
        step = model["steps"][idx]
        assert [step["gone"], step["n"]] == review[field]
    assert "30 Dec 2026" in model["asof"] and "30 December 2026 · 01:00–01:30 UTC · Saved watch-only reviews" in roadmap
    assert model["steps"][0]["proof"] == "Read the 01:00–01:30 UTC market check"
    assert '<b>Saved evidence</b>' in roadmap and '<summary>What happened in the 01:00–01:30 UTC sample?</summary>' in roadmap
    assert re.search(r'<a href="PriceChecks\.html"[^>]*>Earlier 12 watch-only scans', roadmap)
    assert not any(label in roadmap for label in ("Latest evidence", "the latest sample", "Read the latest market check"))
    return True


if __name__ == "__main__":
    check()
    print("PASS all three files, six seals, independent review, refusal order, ten cells, four historical labels and summary.")
