"""Falsification controls for the issuer review. No feed or listing inference."""
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]


def venue(raw, provider, sec_exchange):
    """Accept only the two established source namespaces. Alias never replaces raw."""
    if (raw, provider) == ("XNAS", "nasdaq") and sec_exchange in ("Nasdaq", None):
        alias, mic = "XNAS", "XNAS"
    elif (raw, provider, sec_exchange) == ("NYSE", "sec", "NYSE"):
        alias, mic = "XNYS", None
    else:
        raise ValueError("unverified_listing_label")
    return dict(raw=raw, sec_label=sec_exchange, lookup_alias=alias, verified_mic=mic)


def challenge():
    base = runpy.run_path(str(HERE / "verify.py"))
    mapping = base["run"]()  # also verifies the inventory and US/IL source digests
    world = LAB / "world33"
    rows = json.loads((world/"operator/Listings.json").read_bytes())["rows"]
    src = world/"dataset/first/inputs"
    sec = json.loads((src/"sec.json").read_bytes())["data"]
    nas = (src/"nasdaq.txt").read_text(encoding="utf-8-sig").splitlines()
    tests = []
    for symbol in mapping["summary"]["missing_cik"] + ["AMD", "FOX", "ALL"]:
        u, = [r for r in rows if r["country"] == "US" and r["symbol"] == symbol]
        il, = [r for r in rows if r["venue"] == "XTAE" and r["symbol"] == symbol]
        records = [(i, r) for i, r in enumerate(sec, 1) if r[2] == symbol]
        if u["venue"] == "XNAS":
            fields = nas[u["line"]-1].split("|")
            assert fields[:2] == [symbol, u["name"]] and fields[3] == "N"
            assert fields[6] == u["etf_flag"]
        if u["issuer_id"] is None:
            assert not records and u["etf_flag"] == "Y" and il["kind"] == "common"
            status, market = "missing_cik_us_etf", None
        else:
            assert base["sec_match"](u, records) == "matched"
            market = records[0][1][3]
            assert symbol in ("AMD", "FOX", "ALL") and il["name"] != records[0][1][1]
            status = "distinct_directory_names"
        assert il["issuer_id"] is None and il["kind"] == "common"
        tests.append(dict(symbol=symbol, status=status, us_name=u["name"],
                          us_venue=venue(u["venue"], u["provider"], market),
                          nasdaq_line=u["line"] if u["venue"]=="XNAS" else None,
                          sec_row=u["sec_line"], issuer_id=u["issuer_id"],
                          il_venue="XTAE", il_name=il["name"], figi=il["figi"],
                          issuer_link=False))
    bad = [("IEX", "sec", "NYSE"), ("IEXG", "nasdaq", "Nasdaq"),
           ("NYSE", "sec", "IEX"), ("XNAS", "nasdaq", "IEX"),
           ("XNYS", "sec", "NYSE"), ("NYSE", "nasdaq", "Nasdaq"),
           ("XNAS", "nasdaq", "NYSE")]
    for args in bad:
        try:
            venue(*args)
        except ValueError as exc:
            assert str(exc) == "unverified_listing_label"
        else:
            raise AssertionError(args)
    assert len(tests) == 8 and not any(t["issuer_link"] for t in tests)
    aliases = [venue("XNAS", "nasdaq", "Nasdaq"), venue("NYSE", "sec", "NYSE")]
    assert aliases[0]["verified_mic"] == "XNAS" and aliases[1]["verified_mic"] is None
    return dict(excluded=tests, aliases=aliases, rejected_venue_controls=len(bad), iex_replaces_listing=False)


def run():
    data = challenge()
    assert data == json.loads((HERE/"Disproof.json").read_bytes())
    return data


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
