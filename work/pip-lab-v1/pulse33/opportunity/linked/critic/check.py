"""Synthetic US quote-target challenge. Uses no reader, credentials or live data."""
import json
from pathlib import Path
from runpy import run_path

GUARD = Path(__file__).resolve().parents[1] / "guard.py"
KEYS = (
    ("US", "XNAS", "ESLT", "sec:cik:0001027664"),
    ("US", "XNAS", "TSEM", "sec:cik:0000928876"),
    ("US", "XNAS", "NICE", "sec:cik:0001003935"),
    ("US", "NYSE", "TEVA", "sec:cik:0000818686"),
    ("US", "NYSE", "ICL", "sec:cik:0000941221"),
)
CLASS = {"ESLT": "ordinary_share", "TSEM": "ordinary_share", "NICE": "ADS",
         "TEVA": "unknown", "ICL": "unknown"}


def row(key):
    country, venue, symbol, issuer = key
    return dict(country=country, venue=venue, symbol=symbol,
                cik=issuer.removeprefix("sec:cik:"), currency="USD", feed="iex")


def challenge(target):
    counts = dict(accepted=0, permission=0, identity=0, schema=0, conversion=0, outside=0)

    def reject(category, selection, **kwargs):
        try:
            target(selection, **kwargs)
        except ValueError:
            counts[category] += 1
        else:
            raise AssertionError((category, selection, kwargs))

    for key in KEYS:
        chosen = row(key)
        reply = target(chosen, approved=True)
        assert chosen == row(key)
        assert type(reply) is dict and type(reply["key"]) is tuple and reply["key"] == key
        assert (reply["country"], reply["currency"], reply["feed"]) == ("US", "USD", "iex")
        assert reply["tase_price"] is None and reply["cross_apply"] is False
        assert reply["iex_eligible"] is None and reply["tradable"] is False
        assert reply["class"] == CLASS[key[2]] and reply["orders"] == 0 and reply["research_only"] is True
        counts["accepted"] += 1

        reject("permission", chosen)
        for flag in (False, 1, "true", None):
            reject("permission", chosen, approved=flag)
        for alt in KEYS:
            if alt != key:
                reject("identity", chosen | {"cik": row(alt)["cik"]}, approved=True)
                reject("identity", chosen | {"symbol": alt[2]}, approved=True)
        for field, bad in {
            "venue": ("IEX", "iex", "XTAE", "XNYS", "NYSE" if key[1] == "XNAS" else "XNAS"),
            "feed": ("IEX", "sip", "xnas", key[1], "delayed_sip"),
            "country": ("IL", "us", "US "),
            "currency": ("ILS", "agorot", "usd", "USD "),
            "symbol": (key[2].lower(), key[2] + ".TA", key[2] + " ", key[2] + ".A"),
            "cik": (key[3], chosen["cik"].lstrip("0"), int(chosen["cik"]), "0000000000"),
        }.items():
            for value in bad:
                reject("identity", chosen | {field: value}, approved=True)
        for field in chosen:
            reject("schema", {k: v for k, v in chosen.items() if k != field}, approved=True)
            for value in (None, True, [], {}):
                reject("schema", chosen | {field: value}, approved=True)
        for field, value in {"ratio": "1:1", "ads_ratio": 1, "fx": "3.6", "price_ils": "12.3",
                             "tase_price": None, "cross_apply": False, "destination": "XTAE",
                             "price_kind": "reference", "unit": "agorot", "approved": True,
                             "issuer_id": key[3], "second": row(KEYS[0])}.items():
            reject("conversion", chosen | {field: value}, approved=True)
        reject("outside", chosen | dict(venue="XTAE", country="IL", currency="ILS"), approved=True)
    for selection in (None, [], "NICE", 1, {}, [row(KEYS[0]), row(KEYS[1])],
                      row(("US", "XNAS", "AMD", "sec:cik:0000002488")),
                      row(("US", "XNAS", "LUMI", "sec:cik:0001003935")),
                      row(("US", "XNAS", "TEVA", "sec:cik:0001003935"))):
        reject("outside", selection, approved=True)
    return counts


def run():
    api = run_path(str(GUARD))
    counts = challenge(api["target"])
    counts.update(bound=0, binding_refused=0)
    pairs = api["paired_directory"]()["pairs"]
    assert len(pairs) == len(KEYS)
    for i, key in enumerate(KEYS):
        symbol = key[2]
        pair, = (p for p in pairs if p["us"]["symbol"] == symbol)
        assert pair["us"]["instrument_type"] == CLASS[symbol]
        assert pair["verified_issuer_or_depositary_ratio"] is None
        assert pair["same_security"] is None and pair["cross_apply"] is False
        hint = pair["nasdaq_description_ordinary_shares_per_ads"]
        assert (type(hint) is int and hint == 1) if symbol == "NICE" else hint is None
        il = pair["tel_aviv"]
        assert il["price"] is None and il["quote_unit"] is None
        assert (il["country"], il["venue"], il["symbol"]) == ("IL", "XTAE", symbol)
        valid = dict(reply_symbol=symbol, reply_feed="iex", reply_currency="USD",
                     destination=key, approved=True)
        assert api["bind"](row(key), **valid) == api["target"](row(key), approved=True)
        counts["bound"] += 1
        other = KEYS[i - 1]
        for bad in ({"destination": ("IL", "XTAE", symbol, il["figi"])},
                    {"destination": key[:3] + (other[3],)}, {"destination": list(key)},
                    {"destination": other}, {"reply_symbol": other[2]}, {"reply_feed": "sip"},
                    {"reply_currency": "ILS"}, {"approved": 1}):
            try:
                api["bind"](row(key), **(valid | bad))
            except ValueError:
                counts["binding_refused"] += 1
            else:
                raise AssertionError((symbol, bad))
    return counts


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True))
