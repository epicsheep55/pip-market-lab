"""Add scoped vendor share classes to the base inventory without new prices.

Only the team's own adjacent resolver is loaded at import. The two public
functions read their arguments only and preserve each row's original position.
"""
from collections import Counter, defaultdict
from pathlib import Path
import re
from runpy import run_path
from urllib.parse import quote


_base = run_path(str(Path(__file__).resolve().parents[1] / "identity.py"))
_OPEN = ("openfigi_xtae", "openfigi_regions")
_CODES = {
    ("GB","XLON"): ("LN","LI"), ("JP","XTKS"): ("JT",), ("CA","XTSE"): ("CT",),
    ("BR","BVMF"): ("BS",), ("ZA","XJSE"): ("SJ",), ("FR","XPAR"): ("FP",),
    ("AU","XASX"): ("AT","AN"), ("MX","XMEX"): ("MF",), ("DE","XETR"): ("GY",),
    ("HK","XHKG"): ("HK",), ("IN","XNSE"): ("IS",), ("IT","XMIL"): ("IM",),
    ("CN","XSHG"): ("CG",), ("NL","XAMS"): ("NA",), ("CH","XSWX"): ("SE",),
    ("SG","XSES"): ("SP",),
}
_LEGACY = ("BBG00Z2WSFL2", "BBG000BB9KX2")
_FIELDS = ("figi", "composite_figi", "shareclass_figi")


def _valid(value):
    # Restricted to the BBG family in these two observed provider samples.
    if type(value) is not str or not re.fullmatch(r"BBG[0-9BCDFGHJKLMNPQRSTVWXYZ]{8}[0-9]", value):
        return False
    n = sum(sum(divmod(int(ch, 36) * (1 + i % 2), 10)) for i, ch in enumerate(value[:-1]))
    return (n + int(value[-1])) % 10 == 0


def _vendor(r):
    o = _base["canonical"](r)
    errors = set(o["issues"])
    market = (o["country"], o["venue"])
    scope = {("IL", "XTAE"): ("IT",)} if r["source"] == "openfigi_xtae" else _CODES
    o["scope"] = "openfigi"
    if market not in scope or r.get("exch_code") not in scope[market]:
        errors.add("source_market")
        o["listing_id"] = None
    elif o["listing_id"]:
        o["listing_id"] = f"{market[0]}:openfigi:{market[1]}:{quote(o['symbol'], safe='')}"
    ids = tuple(r.get(f) for f in _FIELDS)
    if not all(map(_valid, ids)) or len(set(ids)) != 3:
        errors.add("figi")
    if (r.get("kind") != "common" or r.get("issuer_id") is not None
            or r.get("isin") is not None):
        errors.add("source_identity")
    if r.get("price_kind") != "none" or any(r.get(k) is not None for k in
            ("price", "currency", "asof", "prior", "prior_asof", "volume")):
        errors.add("inventory_only")
    o.update(issuer_id=None, security_id=None,
             shareclass_id=None if errors else "figi:" + ids[2],
             freshness_conflict=ids[0] in _LEGACY, issues=sorted(errors))
    return o


def canonical(row):
    if isinstance(row, dict) and row.get("source") in _OPEN:
        return _vendor(row)
    return _base["canonical"](row) | dict(shareclass_id=None, freshness_conflict=False)


def resolve(rows):
    """Descriptive class linkage only. No listing is certified as active."""
    rows = [r if isinstance(r, dict) else {} for r in rows]
    vendor = {i for i, r in enumerate(rows) if r.get("source") in _OPEN}
    original = iter(_base["resolve"](r for i, r in enumerate(rows) if i not in vendor))
    out = [_vendor(r) if i in vendor else next(original) | dict(
           shareclass_id=None, freshness_conflict=False) for i, r in enumerate(rows)]
    signatures = {i: _base["_signature"](rows[i]) for i in vendor}
    copies = Counter(signatures.values())
    identities, roles = defaultdict(set), defaultdict(set)
    checks = {}
    for i in vendor:
        r, o = rows[i], out[i]
        if o["issues"]:
            continue
        venue, composite, share = ids = tuple(r[field] for field in _FIELDS)
        for field, value in zip(_FIELDS, ids):
            roles[value].add(field)
        keys = (("listing", o["listing_id"]), ("venue", venue), ("composite", composite))
        identities[keys[0]].add(ids)
        identities[keys[1]].add((o["listing_id"], composite, share))
        identities[keys[2]].add((o["country"], share))
        checks[i] = (ids, keys)
    markets = defaultdict(set)
    eligible = set()
    for i in vendor:
        o = out[i]
        errors = set(o["issues"])
        conflict = bool(errors - {"inventory_only"})
        if i in checks:
            ids, keys = checks[i]
            conflict = any(len(roles[f]) > 1 for f in ids) or any(len(identities[k]) > 1 for k in keys)
        duplicate = signatures[i] is not None and copies[signatures[i]] > 1
        if not errors and not conflict and not o["freshness_conflict"]:
            eligible.add(i)
            markets[o["shareclass_id"]].add((o["country"], o["venue"]))
        if conflict:
            errors.add("identity_conflict")
            o["shareclass_id"] = None
        if duplicate:
            errors.add("duplicate")
        if o["freshness_conflict"]:
            errors.add("freshness_conflict")
        errors.update(("no_comparable_price", "no_comparable_prior"))
        o.update(identity_conflict=conflict, duplicate=duplicate, dual_listed=False,
                 price_usable=False, prior_usable=False, price_conflict=False,
                 prior_conflict=False, issuer_multi_listing=False, issues=sorted(errors))
    labels = defaultdict(set)
    for i, (r, o) in enumerate(zip(rows, out)):
        o["shareclass_linked"] = i in eligible and len(markets[o["shareclass_id"]]) > 1
        if o["listing_id"]:
            labels["symbol", o["symbol"]].add(o["listing_id"])
            if type(r.get("name")) is str and r["name"].strip():
                labels["name", r["name"]].add(o["listing_id"])
    for r, o in zip(rows, out):
        for field in ("symbol", "name"):
            value = r.get(field)
            o[field + "_collision"] = bool(o["listing_id"] and type(value) is str
                                             and len(labels[field, value]) > 1)
    return out
