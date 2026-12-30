"""No feed calls. Check an approved US destination without routing any price to Tel Aviv."""
from hashlib import sha256
import json
from pathlib import Path


def _rows():
    blob = Path(__file__).resolve().with_name("months").joinpath("Mapping.json").read_bytes()
    if sha256(blob).hexdigest() != "c8086469eee2d51893605c8fc472169a1c039518bed678fa4f404fee0fdbc9ec":
        raise ValueError("identity_review_required")
    return json.loads(blob)["rows"]


def _us(r):
    return {"country":"US","venue":r["us_venue"],"symbol":r["symbol"],
            "cik":r["cik"],"currency":"USD","feed":"iex"}


def target(selection, *, approved=False):
    """Return one US-only routing key, never a quote, license grant or live asset check."""
    if approved is not True:
        raise ValueError("explicit_scope_required")
    if type(selection) is not dict or not all(type(k) is str and type(v) is str
                                              for k,v in selection.items()):
        raise ValueError("invalid_identity")
    match = [r for r in _rows() if selection==_us(r)]
    if len(match) != 1:
        raise ValueError("unconfirmed_us_identity")
    r=match[0]
    return {"key":("US", r["us_venue"],r["symbol"],r["issuer_id"]),"country":"US",
            "currency":"USD","feed":"iex","tase_price":None,"cross_apply":False,
            "iex_eligible":None,"tradable":False,"class":r["us_kind"],
            "source_scope":"retained_us_directory","orders":0,"research_only":True}


def bind(selection, *, reply_symbol, reply_feed, reply_currency, destination, approved=False):
    """Check request/response identifiers only after the caller's own authenticated read.

    A transport must independently attest the response came from the intended US feed.
    No prices, conversion factors, other destinations or account metadata enter this function.
    """
    item=target(selection,approved=approved)
    if (type(destination) is not tuple or not all(type(i) is str for i in destination)
        or destination != item["key"]):
        raise ValueError("wrong_destination")
    observed=(reply_symbol,reply_feed,reply_currency)
    if (not all(type(i) is str for i in observed)
        or observed!=(item["key"][2],"iex","USD")):
        raise ValueError("wrong_feed_or_symbol")
    return item


def paired_directory():
    """Evidence view for humans. This unordered relationship carries no pricing right."""
    entries=[]
    for r in _rows():
        symbol=r["symbol"]
        ratio_hint=1 if symbol=="NICE" else None
        entries.append({
            "us":dict(_us(r),issuer_id=r["issuer_id"],name=r["sec_name"],
                      instrument_type=r["us_kind"],sec_row=r["sec_row"],
                      nasdaq_line=r["nasdaq_line"],iex_eligible=None),
            "tel_aviv":{"country":"IL","venue":"XTAE","symbol":symbol,"figi":r["figi"],
                        "name":r["il_name"],"price":None,"quote_unit":None},
            "issuer_link":r["status"],"events":r["issuer_events"],
            "nasdaq_description_ordinary_shares_per_ads":ratio_hint,
            "verified_issuer_or_depositary_ratio":None,
            "cross_apply":False,"same_security":None})
    return {"as_of_directory_utc":"2026-12-30T15:44:27Z","research_only":True,
            "orders":0,"price_observations":0,"pairs":entries}
