"""Offline review priorities for rows from ../Contract.md. Pure standard-library API."""
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
import json
import re
from statistics import median

EQUITY = ("common", "adr", "reit")
DASH = ("UNKNOWN", "NONE", "NULL", "N/A", "-", "UNSPECIFIED")
PAIR_META = ("source", "country", "symbol", "venue", "currency", "price_kind",
             "isin", "kind", "unit", "series", "price_unit", "share_class")


def iso(day):
    if type(day) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",day):
        try:
            return date.fromisoformat(day)
        except ValueError:
            pass
    return None


def label(value):
    if (type(value) is str and value.strip() == value and value
            and value.isprintable() and value.upper() not in DASH):
        return value
    return None


def amount(v):
    if (type(v) is str and len(v) <= 80
            and re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.[0-9]+)?",v)):
        q = Fraction(v)
        if q > 0:
            return q
    return None


def major_unit(row, currency):
    """Normalized major-unit fields only. Original upstream units may be labelled raw_*."""
    for field in ("unit", "price_unit"):
        if field in row:
            unit = label(row[field])
            if unit is None or not currency:
                return False
            if unit not in ("major", "major_per_share", "major per share",
                            "currency_major", currency, currency+" per share"):
                return False
    return True


def pct(value):
    """Ratio to percent. Round half-even for display after ranking."""
    units = round(value*10**10)
    whole, decimals = divmod(abs(units),10**8)
    return ("-" if units < 0 else "") + f"{whole}.{decimals:08d}"


def stable(item):
    return json.dumps(item, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",",":"))


def inspect(row, wanted):
    reasons = []
    keys = ["source", "country", "venue", "symbol", "currency"]
    source, country, venue, symbol, currency = (label(row.get(k)) for k in keys)
    if not re.fullmatch("[a-z][a-z0-9_-]*",source or ""):
        reasons.append("source_unknown")
    if not re.fullmatch("[A-Z]{2}",country or ""):
        country = None
        reasons.append("country_unknown")
    if not venue:
        reasons.append("venue_unknown")
    if not symbol:
        reasons.append("symbol_unknown")
    if not re.fullmatch("[A-Z]{3}",currency or "") or currency in ("XXX","XTS","ILA"):
        currency = None
        reasons.append("currency_unknown")
    if not major_unit(row,currency):
        reasons.append("unit_unconfirmed")
    if row.get("kind") not in EQUITY:
        reasons.append("outside_stock_types")
    if row.get("price_kind") != "close":
        reasons.append("not_close")
    day, prior = (iso(row.get(k)) for k in ("asof","prior_asof"))
    age = (wanted-day).days if day else None
    gap = (day-prior).days if day and prior else None
    if day is None:
        reasons.append("date_missing" if row.get("asof") is None else "date_invalid")
    elif day != wanted:
        reasons.append("older" if day < wanted else "future")
    if prior is None:
        reasons.append("previous_date_missing" if row.get("prior_asof") is None else "previous_date_invalid")
    elif gap is not None and not (1 <= gap <= 7):
        reasons.append("date_gap")
    price, base = (amount(row.get(k)) for k in ("price","prior"))
    for field, value in (("price",price),("prior",base)):
        if value is None:
            reasons.append(field + ("_missing" if row.get(field) is None else "_invalid"))
    for k in PAIR_META:
        field = "prior_" + k
        if field in row and (not label(row.get(k)) or row.get(k) != row[field]):
            reasons.append(field+"_mismatch")
    identity = (country, venue, symbol) if country and venue and symbol else None
    current = (day == wanted and row.get("price_kind") == "close" and price is not None
               and currency and "source_unknown" not in reasons and "unit_unconfirmed" not in reasons)
    # A mismatched prior is not evidence against a different, validated prior.
    # Preserve independent disagreements about the current listing/price.
    evidence = (price, currency, label(row.get("kind")), label(row.get("isin")),
                base if not reasons else None, prior if not reasons else None,
                label(row.get("share_class"))) if current else None
    d = dict(age_days=age, gap_days=gap, return_pct=None, peer_count=None,
             median_pct=None, deviation_pp=None, rank=None, reasons=reasons, representative=False)
    if reasons:
        return d, identity, evidence, None
    return d, identity, evidence, price/base-1


def category(items, ids, fields):
    groups = defaultdict(list)
    for i, row in enumerate(items):
        groups[tuple(label(row.get(k)) for k in fields)].append(i)
    out = []
    for attrs, indexes in sorted(groups.items(), key=lambda x:tuple(v or "" for v in x[0])):
        records = [items[i]["diagnostic"] for i in indexes]
        out.append(dict(zip(fields,attrs), rows=len(indexes),
                        listings=len({ids[i] for i in indexes if ids[i] is not None}),
                        priced=sum(amount(items[i].get("price")) is not None for i in indexes),
                        comparable=sum(r["representative"] for r in records),
                        ranked=sum(r["rank"] is not None for r in records)))
    return out


def screen(rows, asof):
    """Preserve each normalized row. Rank eligible representatives within exact date pairs."""
    wanted = iso(asof)
    if wanted is None:
        raise ValueError("Supply an explicit YYYY-MM-DD effective date")
    items, ids, signals = [], [], []
    claims, valid = defaultdict(list), defaultdict(list)
    for i,row in enumerate(sorted(rows,key=stable)):
        if type(row) is not dict or "diagnostic" in row:
            raise ValueError("Expected an original normalized object")
        info, key, evidence, signal = inspect(row,wanted)
        items.append(dict(row, diagnostic=info))
        ids.append(key)
        signals.append(signal)
        if key and evidence is not None:
            claims[key].append((i,evidence))
        if signal is not None:
            valid[key].append(i)

    # Different verified close claims on the same listing/date cannot be reconciled
    # by selecting the best return. Holdings and other dates do not vote on closes.
    groups = defaultdict(list)
    conflicts = set()
    for key, records in claims.items():
        evidence = [e for i,e in records]
        if any(len({x for x in axis if x is not None})>1 for axis in zip(*evidence)):
            conflicts.add(key)
            for i,_ in records:
                items[i]["diagnostic"]["reasons"].append("conflict")
    for key,indexes in valid.items():
        if key in conflicts:
            continue
        for i in indexes:
            items[i]["diagnostic"]["return_pct"] = pct(signals[i])
        for i in indexes[1:]:
            items[i]["diagnostic"]["reasons"].append("duplicate")
        first = indexes[0]
        items[first]["diagnostic"]["representative"] = True
        group = tuple(items[first][k] for k in ("country","venue","currency","asof","prior_asof"))
        groups[group].append(first)

    watch = []
    for group, indexes in sorted(groups.items()):
        for i in indexes:
            items[i]["diagnostic"]["peer_count"] = len(indexes)-1
        if len(indexes) < 3:
            for i in indexes:
                items[i]["diagnostic"]["reasons"].append("insufficient_peers")
            continue
        mid = median(signals[i] for i in indexes)
        distances = {i:abs(signals[i]-mid) for i in indexes}
        order = sorted(indexes, key=lambda i:(-distances[i],ids[i]))
        last = None
        for pos,i in enumerate(order,1):
            if last != distances[i]:
                rank = pos
                last = distances[i]
            items[i]["diagnostic"].update(median_pct=pct(mid),deviation_pp=pct(last),rank=rank)
            watch.append(items[i])
    reasons = Counter(r for item in items for r in item["diagnostic"]["reasons"])
    summary = dict(rows=len(items), listings=len(set(ids)-{None}),
                   priced=sum(amount(row.get("price")) is not None for row in items),
                   comparable=sum(map(len,groups.values())), ranked=len(watch),
                   conflicting_listings=len(conflicts), reasons=dict(sorted(reasons.items())))
    return dict(asof=asof, summary=summary, sectors=category(items,ids,("sector",)),
                venues=category(items,ids,("country","venue")), items=items, watchlist=watch)
