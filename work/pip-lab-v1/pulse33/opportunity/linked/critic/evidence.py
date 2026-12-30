"""Read-only evidence replay for the archived world33 and news33 sets."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

LAB = Path(__file__).resolve().parents[4]
WORLD = LAB / "world33"
TARGET = {"ESLT", "ICL", "NICE", "TSEM", "TEVA"}


def pinned(path, expected):
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == expected, path.name
    return raw


def run():
    directory = WORLD / "dataset" / "first" / "inputs"
    original = pinned(directory / "nasdaq.txt",
                      "8a5f9fe98c6ec5f78ca99d127f34d9df4041474c6ab9c6704ad9129d9c315948")
    listings = json.loads(pinned(WORLD / "operator" / "Listings.json",
                                 "09dade6c1ea15d86d413f2af021b76d94026001c866db32d2498b69f8237db21"))["rows"]
    symbols = {country: {r["symbol"] for r in listings if r["country"] == country}
               for country in ("IL", "US")}
    shared = symbols["US"] & symbols["IL"]
    assert len(shared) == 93 and TARGET | {"AMD"} <= shared

    def side(country):
        records = [r for r in listings if r["country"] == country and r["symbol"] in TARGET | {"AMD"}]
        result = {r["symbol"]: r for r in records}
        assert len(records) == len(result) == 6
        return result

    us, il = side("US"), side("IL")
    assert us["AMD"]["name"].startswith("Advanced Micro Devices,")
    assert il["AMD"]["name"] == "AMIAD WATER SYSTEMS LTD"
    entries = [(i, s, label) for i, row in enumerate(original.decode().splitlines(), 1)
               for s, label, *_ in [row.split("|")] if s in TARGET]
    assert entries == [
        (1659, "ESLT", "Elbit Systems Ltd. - Ordinary Shares"),
        (3424, "NICE", "NICE Ltd - American Depositary Shares each representing one Ordinary Share"),
        (4994, "TSEM", "Tower Semiconductor Ltd. - Ordinary Shares"),
    ]
    for i, s, label in entries:
        assert (us[s]["venue"], us[s]["line"], us[s]["name"]) == ("XNAS", i, label)
    sec = json.loads(pinned(directory / "sec.json",
                           "e9e87a6f8a8a678a7072636fa0c0f67db8a77d603ccf74402ac339bbf151cf33"))
    assert sec["fields"] == ["cik", "name", "ticker", "exchange"]
    for s in ("TEVA", "ICL"):
        assert [v for _, _, ticker, v in sec["data"] if ticker == s] == ["NYSE"]
        assert (us[s]["kind"], us[s]["subtype"]) == ("unknown", "issuer_only")
    assert {s for s in TARGET if us[s]["price_kind"] == "reference"} == TARGET - {"TEVA"}
    assert us["TEVA"]["price"] is None
    assert all(us[s]["price_source"] == "sec_ftd" and us[s]["asof"].startswith("2026-11")
               for s in TARGET - {"TEVA"})

    root = WORLD / "opportunity" / "first"
    local = []
    for i, digest in enumerate((
        "0028dc794941450814fa46267c28694bb71d213b690753770d1445b2898a5217",
        "e84a3a98c10e4d7f0d8fca1a9b17b8b8492aaf3b72fde450ef48e37535eee5f4",
        "38159101c0ac4af7a6d98ef8d85d894f153bde34fadb899a336a88d56c88a2d7",
    ), 1):
        local.extend(r for r in json.loads(pinned(root / "evidence" / f"page-{i:02}.json", digest))["data"]
                     if r["ticker"] in TARGET)
    assert Counter(r["ticker"] for r in local) == Counter(TARGET)
    for r in local:
        line = il[r["ticker"]]
        assert (line["venue"], r["exchCode"], r["securityType"]) == ("XTAE", "IT", "Common Stock")
        assert (line["figi"], line["shareclass_figi"]) == (r["figi"], r["shareClassFIGI"])
        assert all(line[k] is None for k in ("issuer_id", "dual_listed", "price", "currency"))
        assert not us[r["ticker"]].get("shareclass_figi")

    history = pinned(WORLD / "dataset" / "history" / "projection.jsonl",
                     "57ecac887c60f528b4f24b124ac5961a96c141f0aa3025323599176c9b753927")
    abbreviations = Counter((s, label) for _, _, _, s, label, _ in map(json.loads, history.splitlines())
                            if s in TARGET)
    assert abbreviations == {("ESLT", "ELBIT SYSTEMS LTD"): 7, ("ICL", "ICL GROUP LTD"): 5,
                             ("NICE", "NICE LTD SPONSORED ADR"): 3,
                             ("TEVA", "TEVA PHARM IND LTD SHS 1 UT RE"): 5,
                             ("TSEM", "TOWER SEMICONDUCTOR LTD ORD SH"): 3}
    releases = json.loads(pinned(LAB / "news33" / "opportunity" / "Associations.json",
                                 "4fb443062e1195b0750206eb36b8e9164a0c3a290db7bb1e5ca47732476c388f"))
    supported = Counter()
    for obj in releases:
        s = obj["id"].split("-")[1].upper()
        if s in TARGET:
            assert {(r["country"], r["venue"], r["symbol"], r["url"]) for r in obj["evidence"]} == {
                ("US", us[s]["venue"], s, obj["issuer_url"]), ("IL", "XTAE", s, obj["issuer_url"])}
            supported[s] += 1
    assert supported == {"TEVA": 1, "TSEM": 2}
    return {"symbol_overlap": len(shared), "us_directory_classes": len(entries),
            "issuer_associations": dict(supported), "settlement_abbreviations": abbreviations.total(),
            "directory_ratio_only": {"NICE": 1}, "dated_issuer_ratios": 0,
            "linked_shareclass_ids": sum(bool(us[s].get("shareclass_figi")) for s in TARGET)}


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
