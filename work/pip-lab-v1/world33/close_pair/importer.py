"""Optional authorized close pairs. No uploader, network, clock default or writes."""
from datetime import datetime
from decimal import Decimal, localcontext, Context
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import stat

ROOT = Path(__file__).resolve().parents[1]
MAX_BYTES = 4 * 1024 * 1024
MAX_ROWS = 10000
HEADER = ("country,venue,symbol,instrument_id,currency,unit,asof,price,prior_asof,"
          "prior,source_id,source_ref,published_utc,retrieved_utc,price_kind,"
          "adjustment,continuity,authorized")
FIELDS = HEADER.split(",")
PINS = {
    "validation/sessions.py": "2efd07238fd4091e8188bea1b6812e1ae445333ea1ac3a79f1442529d1b7f553",
    "dataset/first/source.json": "02262e9fd2b79f35ee3f35948a0ed4a531733a353d5e1dc9c949b3224cac90c9",
    "dataset/first/rows.jsonl": "98af5817bced9ad9c9739c2592c3bd0e576c8fa6ff0f0ef6d3a363ba402318b2",
    "opportunity/first/source.json": "076c736d27bb546454063e4b318f5c7665d61f8a014720ec0c0d69ad951a6434",
    "opportunity/first/rows.jsonl": "7af93726b71227f1a7613e128abcced26df9542bb2940c44d77613cf439ef58b",
}
UTC_STAMP = re.compile(r"2026-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")
MARK = re.compile(r"(?:0|[1-9][0-9]{0,14})(?:\.[0-9]{1,8})?")
INVALID_LABEL = re.compile(
    r"(?:^|[_-])(?:na|n_a|none|null|unknown|nil|unspecified|unverified|missing|blank|"
    r"undefined|placeholder|tbd|api_?key|key|secret|token|password|bearer|auth|"
    r"credential|private|sk|pk|wallet|session|http|https|ftp)(?:[_-]|$)", re.I)
EXAMPLE_LABEL = re.compile(
    r"synthetic|example|sample|demo|dummy|fiction|fabricat|fixture|fictit|simulat|"
    r"placeholder|mock|fake|(?:^|[_-])test(?:[0-9]*)(?:[_-]|$)", re.I)


def _stamp(value):
    if type(value) is str and UTC_STAMP.fullmatch(value):
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            pass
    return None


def _read(name):
    """Only code-owned, fixed-size-bounded dependencies. Never a CSV-supplied path."""
    p = ROOT
    for component in name.split("/"):
        p /= component
        s = p.lstat()
        if stat.S_ISLNK(s.st_mode) or getattr(s, "st_file_attributes", 0) & 1024:
            raise ValueError("linked dependency")
    if not stat.S_ISREG(s.st_mode) or not 0 < s.st_size <= MAX_BYTES:
        raise ValueError("invalid dependency")
    with p.open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    if sha256(data).hexdigest() != PINS[name]:
        raise ValueError("dependency changed")
    return data


@lru_cache(maxsize=2)
def _index(data):
    result = {}
    for record in data.splitlines():
        row = json.loads(record)
        key = (row["country"], row["venue"], row["symbol"])
        if key in result:
            raise ValueError("ambiguous directory")
        result[key] = row
    return result


def _catalog():
    _read("validation/sessions.py")
    clock = runpy.run_path(str(ROOT/"validation"/"sessions.py"))
    by_market = {}
    for country, stem in (("US", "dataset/first/"), ("IL", "opportunity/first/")):
        receipt = json.loads(_read(stem+"source.json"))
        records = _index(_read(stem+"rows.jsonl"))
        if len(records) != receipt["rows"] or receipt["hashes"]["rows.jsonl"] != PINS[stem+"rows.jsonl"]:
            raise ValueError("directory mismatch")
        by_market[country] = (_stamp(receipt["retrieved_utc"]), records)
    return clock, by_market


def _identity(row):
    if row["country"] == "US":
        if (row["venue"] == "XNAS" and row["provider"] == "nasdaq"
                and row["kind"] in ("common", "adr", "reit")
                and row["etf_flag"] == row["nextshares"] == row["financial_status"] == "N"
                and re.fullmatch(r"sec:cik:[0-9]{10}", row["issuer_id"] or "")):
            return row["issuer_id"]
    elif (row["country"] == "IL" and row["venue"] == "XTAE" and row["kind"] == "common"
          and row["symbol"] != "RADA" and row["figi"] != "BBG00Z2WSFL2"
          and re.fullmatch(r"[A-Z][A-Z0-9-]{0,15}", row["symbol"])):
        return row["figi"]
    return None


def _normalize(value, unit):
    if not MARK.fullmatch(value):
        return None
    with localcontext(Context(prec=30)):
        n = Decimal(value)
        if n > 0:
            return format(n.scaleb(-2 if unit == "agorot" else 0).normalize(), "f")
    return None


def _parse(blob):
    # A restricted CSV dialect. Every supported field is an unquoted ASCII token.
    if type(blob) is not bytes or not 1 <= len(blob) <= MAX_BYTES:
        return None, "invalid_size_or_type"
    raw = blob.replace(b"\r\n", b"\n")
    if raw.count(b"\n") > MAX_ROWS+1:
        return None, "row_limit"
    if not raw.isascii() or re.search(rb'[^!-~\n]|"', raw):
        return None, "invalid_characters"
    lines = raw.removesuffix(b"\n").decode("ascii").split("\n")
    if not lines or lines[0] != HEADER:
        return None, "invalid_header"
    if len(lines) <= 1:
        return None, "no_rows"
    if len(lines) > MAX_ROWS+1:
        return None, "row_limit"
    return lines[1:], None


def _check(r, key, at, clock, directory, synthetic):
    country, venue, symbol = key
    if country not in directory:
        return "unsupported_market"
    received, by_id = directory[country]
    if at < received:
        return "inventory_after_cutoff"
    item = by_id.get(key)
    if item is None:
        return "listing_not_found"
    ident = _identity(item)
    if not ident:
        return "unsupported_listing"
    if ident != r["instrument_id"]:
        return "instrument_mismatch"
    if r["authorized"] != "yes":
        return "authorization_required"
    if (r["price_kind"], r["adjustment"], r["continuity"]) != (
            "close", "unadjusted", "verified_no_actions"):
        return "unverified_pair"
    provider, ref = r["source_id"], r["source_ref"]
    if (not re.fullmatch(r"[a-z][a-z0-9_]{1,31}", provider)
            or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,47}", ref)
            or INVALID_LABEL.search(provider) or INVALID_LABEL.search(ref)
            or (provider == "synthetic") != synthetic
            or not synthetic and (EXAMPLE_LABEL.search(provider) or EXAMPLE_LABEL.search(ref))):
        return "invalid_provenance"
    unit = r["unit"]
    if ((country == "US" and (r["currency"], unit) != ("USD", "major"))
            or (country == "IL" and (r["currency"] != "ILS" or unit not in ("major", "agorot")))):
        return "invalid_currency_or_unit"
    price, prior = (_normalize(r[f], unit) for f in ("price", "prior"))
    if price is None or prior is None:
        return "invalid_price"
    published, retrieved = map(_stamp, (r["published_utc"], r["retrieved_utc"]))
    if not published or not retrieved or not published <= retrieved <= at:
        return "invalid_chronology"
    out = {f: item[f] for f in ("country", "venue", "symbol", "name", "kind", "issuer_id", "isin", "sector")}
    out.update(source="synthetic" if synthetic else "user_close",
               synthetic=synthetic, instrument_id=ident, currency=r["currency"], unit="major",
               price_kind="close", price=price, prior=prior, asof=r["asof"], prior_asof=r["prior_asof"],
               volume=None, adjustment="unadjusted", continuity="verified_no_actions",
               raw_unit=unit, published_utc=r["published_utc"], retrieved_utc=r["retrieved_utc"],
               provenance_sha256=sha256((provider+"\n"+ref).encode("ascii")).hexdigest(),
               identity_basis="directory_tuple", continuity_basis="supplier_attestation")
    if country == "IL":
        out.update(figi=ident, shareclass_figi=item["shareclass_figi"])
    assess = clock["assess"](out, at, retrieved_utc=retrieved, feed_utc=published)
    if not assess["close_eligible"]:
        return "ineligible_close"
    if assess["prior_state"] != "adjacent_date":
        return "prior_not_adjacent"
    return out


def _batch(csv_bytes, asof_utc, *, synthetic):
    report = dict(status="rejected", rows=[], errors=[], latest={"US": None, "IL": None},
                  input_rows=0, synthetic=synthetic, error_count=0, realtime=False)

    def error(number, code):
        report["error_count"] += 1
        if len(report["errors"]) < 100:
            report["errors"].append(dict(line=number, code=code))
        return report

    at = _stamp(asof_utc)
    if at is None:
        return error(0, "invalid_cutoff")
    lines, problem = _parse(csv_bytes)
    if problem:
        return error(1 if problem == "invalid_header" else 0, problem)
    report.update(input_rows=len(lines), input_sha256=sha256(csv_bytes).hexdigest(), asof_utc=asof_utc)
    try:
        clock, directory = _catalog()
    except (ValueError, OSError, KeyError, ImportError):
        return error(0, "unavailable_dependency")
    report["latest"] = {c: clock["latest"](c, at) for c in directory}
    output, seen = [], set()
    for pos, line in enumerate(lines, 2):
        if len(line) > 512 or line.count(",") != len(FIELDS)-1:
            error(pos, "invalid_shape")
            continue
        values = line.split(",")
        if not all(values):
            error(pos, "missing_field")
            continue
        r = dict(zip(FIELDS, values))
        key = (r["country"], r["venue"], r["symbol"])
        if key in seen:
            error(pos, "duplicate_listing")
            continue
        seen.add(key)
        result = _check(r, key, at, clock, directory, synthetic)
        if isinstance(result, str):
            error(pos, result)
        else:
            output.append(dict(result, input_line=pos))
    if not report["error_count"]:
        report.update(status="ok", rows=output)
    return report


def import_pairs(csv_bytes, asof_utc):
    """Validate one local export as a whole. No filename is ever interpreted."""
    return _batch(csv_bytes, asof_utc, synthetic=False)
