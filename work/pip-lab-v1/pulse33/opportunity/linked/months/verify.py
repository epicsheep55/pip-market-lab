"""Rebuild retained venue identities. No prices, entitlements or external requests."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
WORLD = LAB / "world33"
NEWS = LAB / "news33/opportunity"
FOCUS = ("ESLT", "TSEM", "TEVA", "NICE", "ICL")
VENUES = {"XNAS": "Nasdaq", "NYSE": "NYSE"}


def checked(path, digest):
    content = path.read_bytes()
    assert sha256(content).hexdigest() == digest, path
    return content.decode("utf-8-sig")


def sec_match(us, roster):
    if len(roster) > 1:
        return "ambiguous_sec"
    if not roster or not us.get("issuer_id"):
        return "missing_cik"
    pos, (cik, name, ticker, market) = roster[0]
    if type(cik) is not int or not 0 < cik < 10**10:
        return "invalid_cik"
    if (ticker, market, pos, f"sec:cik:{cik:010d}") != (
            us["symbol"], VENUES[us["venue"]], us["sec_line"], us["issuer_id"]):
        return "conflicting_sec"
    return "matched"


def rebuild():
    listing = json.loads(checked(WORLD / "operator/Listings.json",
        "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"))
    sources = listing["sources"][0]["components"]
    base = WORLD / "dataset/first/inputs"
    sec = json.loads(checked(base/"sec.json", sources["sec"]["sha256"]))
    assert sec["fields"] == ["cik", "name", "ticker", "exchange"]
    nasdaq = checked(base/"nasdaq.txt", sources["nasdaq"]["sha256"]).splitlines()
    roster = defaultdict(list)
    for i, row in enumerate(sec["data"], 1):
        roster[(row[2], row[3])].append((i, row))

    base = WORLD / "opportunity/first/evidence"
    receipt = json.loads(checked(base/"receipt.json",
        "a50c072fdea731a8acf0caa6e9fe76afffa3678db6f1c9f2c5a8eeb28810963d"))
    assert receipt["query"]["micCode"] == "XTAE"
    israel = {}
    for p in receipt["pages"]:
        for raw in json.loads(checked(base / p["file"], p["stored_sha256"]))["data"]:
            if raw["figi"] == raw["compositeFIGI"]:
                continue
            assert raw["ticker"] not in israel
            israel[raw["ticker"]] = raw

    news = json.loads(checked(NEWS/"Events.json",
        "1c7b0c2c76c4a4e388fbb76edd447d925d809dc3dca775d688c0942c41dcb1b2"))
    assoc = json.loads(checked(NEWS/"Associations.json",
        "4fb443062e1195b0750206eb36b8e9164a0c3a290db7bb1e5ca47732476c388f"))
    us, il = {}, {}
    for row in listing["rows"]:
        if row["country"] == "US" and row["venue"] in VENUES:
            bucket = us
        elif (row["country"], row["venue"]) == ("IL", "XTAE"):
            bucket = il
        else:
            continue
        assert row["symbol"] not in bucket
        bucket[row["symbol"]] = row
    assert set(il) == set(israel)

    matches, missing, extras, exact = {}, [], [], []
    for symbol in sorted(us.keys() & il.keys()):
        u, local = us[symbol], il[symbol]
        raw = israel[symbol]
        assert raw["exchCode"] == "IT" and raw["securityType"] == raw["securityType2"] == "Common Stock"
        assert (raw["figi"], raw["name"], raw["shareClassFIGI"]) == (
            local["figi"], local["name"], local["shareclass_figi"])
        assert local["issuer_id"] is None and not local["isin"] and not u["isin"]
        market = VENUES[u["venue"]]
        candidates = roster[(symbol, market)]
        status = sec_match(u, candidates)
        if status == "missing_cik":
            assert not u["issuer_id"] and not candidates
            missing.append(symbol)
            continue
        assert status == "matched", (symbol, status)
        pos, (cik, sec_name, _, _) = candidates[0]
        if symbol == "ESLT":
            assert sec_match(u, []) == "missing_cik"
            assert sec_match(u, candidates*2) == "ambiguous_sec"
            assert sec_match(dict(u, issuer_id="sec:cik:0000000000"), candidates) == "conflicting_sec"
            assert sec_match(dict(u, venue="NYSE"), candidates) == "conflicting_sec"

        ordinary = False
        if market == "Nasdaq":
            fields = nasdaq[u["line"] - 1].split("|")
            assert fields[:2] == [symbol, u["name"]] and fields[3] == "N"
            ordinary = fields[1].endswith(" - Ordinary Shares")
        else:
            assert u["name"] == sec_name and u["provider"] == "sec"

        if local["name"] == sec_name:
            exact.append(symbol)
            if ordinary and symbol not in FOCUS:
                extras.append(symbol)
        if symbol not in FOCUS and symbol not in extras:
            continue
        links = []
        for event in news:
            if not any(x["symbol"] == symbol for x in event["listings"]):
                continue
            assert len(event["listings"]) == 2
            link, = [a for a in assoc if a["id"] == event["id"]]
            assert link["issuer_url"] == event["url"]
            for rec, ident in ((u, u["issuer_id"]), (local, local["figi"])):
                key = {k: rec[k] for k in ("country", "venue", "symbol")}
                assert dict(key, instrument_id=ident) in event["listings"]
                ev, = [a for a in link["evidence"] if a.items() >= key.items()]
                assert ev["url"] == event["url"] and symbol in ev["basis"]
            links.append(event["id"])
        kind = "unknown"
        if ordinary:
            kind = "ordinary_share"
        elif market == "Nasdaq" and "American Depositary Shares" in fields[1]:
            kind = "ADS"
        if not links:
            assert re.sub("[^A-Z0-9]", "", sec_name.upper()) == re.sub("[^A-Z0-9]", "", local["name"])
        matches[symbol] = dict(
            symbol=symbol, us_venue=u["venue"], cik=f"{cik:010d}", issuer_id=u["issuer_id"],
            sec_name=sec_name, sec_row=pos, sec_status=status, us_kind=kind,
            nasdaq_line=u["line"] if market=="Nasdaq" else None,
            il_venue="XTAE", figi=local["figi"], il_name=local["name"], il_kind=local["kind"],
            status="issuer_documented" if links else "directory_candidate",
            issuer_events=links, same_security=None, adr_ratio=None, iex_eligible=None)
    assert extras == ["AUDC", "CAMT", "CGEN", "GILT", "KMDA"]
    assert {s for s,v in matches.items() if v["issuer_events"]} == {"TEVA", "TSEM"}
    assert len(us.keys() & il.keys()) == 93 and len(exact) == 10 and len(missing) == 5
    assert us["AMD"]["name"] != il["AMD"]["name"] and "AMD" not in matches
    return dict(inventory_utc=listing["generated_utc"], rows=[matches[s] for s in FOCUS],
                other_candidates=[matches[s] for s in extras],
                summary=dict(same_symbols=93, sec_matched=93-len(missing), exact_sec_names=len(exact),
                             missing_cik=missing, issuer_documented=2, common_security_verified=0,
                             ticker_only_allowed=False, cross_pricing=False))


def run():
    result = rebuild()
    assert result == json.loads((HERE/"Mapping.json").read_text(encoding="utf-8"))
    return result


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
