"""Listing identity and overlap only. No reads, selection, inferred issuers or quote conversion."""
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal
import re
import unicodedata


_CASE = str.maketrans("abcdefghijklmnopqrstuvwxyz", "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
_REASONS = ("name_conflict", "isin_conflict", "issuer_conflict", "kind_conflict",
            "same_asof_price_conflict", "same_asof_currency_conflict", "same_asof_mixed_price_kinds")


def _text(value, fold=True):
    if type(value) is not str:
        return ""
    value = unicodedata.normalize("NFC", value.strip())
    return value.translate(_CASE) if fold else value


def identity(row):
    """Normalize outer whitespace, NFC and ASCII case. Preserve local punctuation and zeroes."""
    if type(row) is not dict:
        raise ValueError("expected listing object")
    key = tuple(_text(row.get(field)) for field in ("country", "venue", "symbol"))
    if not re.fullmatch("[A-Z]{2}", key[0]) or not all(key):
        raise ValueError("missing or invalid market, venue or local code")
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") for x in key for c in x):
        raise ValueError("unsupported control in listing identifier")
    return key


def _group(rows):
    groups, invalid = defaultdict(list), []
    for index, row in enumerate(rows):
        try:
            key = identity(row)
        except ValueError:
            invalid.append(index)
        else:
            groups[key].append((index, row))
    return groups, invalid


def _quote(row):
    """A price is comparable only within its effective date, major currency and series kind."""
    day, value = row.get("asof"), row.get("price")
    unit, kind = _text(row.get("currency")), row.get("price_kind")
    if (type(day) is not str or type(value) is not str or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value)
            or not re.fullmatch("[A-Z]{3}", unit) or kind not in ("close", "delayed", "holding", "reference")):
        return None
    try:
        if date.fromisoformat(day).isoformat() != day:
            return None
    except ValueError:
        return None
    amount = Decimal(value)
    return (day, unit, kind, amount) if amount > 0 else None


def _issues(group):
    reasons = set()
    for field, label in (("name", "name"), ("isin", "isin"), ("issuer_id", "issuer"), ("kind", "kind")):
        values = {_text(r.get(field), field != "issuer_id") for _, r in group}
        values.discard("")
        if field == "kind":
            values.discard("UNKNOWN")
        if len(values) > 1:
            reasons.add(label + "_conflict")
    currency, kinds, prices = {}, {}, {}
    for _, row in group:
        quote = _quote(row)
        if quote is None:
            continue
        day, unit, kind, amount = quote
        if currency.setdefault(day, unit) != unit:
            reasons.add("same_asof_currency_conflict")
        if kinds.setdefault(day, kind) != kind:
            reasons.add("same_asof_mixed_price_kinds")
        if prices.setdefault((day, unit, kind), amount) != amount:
            reasons.add("same_asof_price_conflict")
    return reasons


def _conflicts(groups):
    return {key: reasons for key, group in groups.items()
            if len(group) > 1 and (reasons := _issues(group))}


def issue_keys(rows):
    """Review holds by listing key. Different names or ID namespaces need reconciliation."""
    return _conflicts(_group(rows)[0])


def summarize(rows):
    """Count input appearances separately from distinct listings. Never identify issuers by symbol."""
    groups, invalid = _group(rows)
    issues = _conflicts(groups)
    reasons = Counter(reason for values in issues.values() for reason in values)
    symbols, venues, issuer_labels = defaultdict(list), defaultdict(set), defaultdict(set)
    duplicates = excess = unusable_prices = 0
    for key, group in groups.items():
        duplicates += len(group) > 1
        excess += len(group) - 1
        labels = {_text(row.get("isin")) for _, row in group} - {""}
        code = next(iter(labels)) if len(labels) == 1 else None
        if code and not re.fullmatch("[A-Z]{2}[A-Z0-9]{9}[0-9]", code):
            code = None
        symbols[key[2]].append(code)
        if code:
            venues[code].add(key[:2])
            issuer_labels[code].update(_text(r.get("issuer_id"), False) for _, r in group if r.get("issuer_id"))
        unusable_prices += sum(r.get("price") is not None and _quote(r) is None for _, r in group)
    reused = [codes for codes in symbols.values() if len(codes) > 1]
    ambiguous = sum(None in codes or len(set(codes)) != 1 for codes in reused)
    return dict(rows=len(groups)+excess+len(invalid), invalid_rows=len(invalid), invalid_examples=invalid[:5],
                listings=len(groups), duplicate_keys=duplicates, duplicate_rows=excess,
                issue_keys=len(issues), issues={reason: reasons[reason] for reason in _REASONS},
                issue_examples=[groups[k][0][0] for k in list(issues)[:5]],
                uncomparable_price_rows=unusable_prices, reused_symbols=len(reused),
                ambiguous_symbols=ambiguous, shared_isin_symbols=len(reused)-ambiguous,
                multi_venue_isins=sum(len(v) > 1 for v in venues.values()),
                isin_issuer_disagreements=sum(len(v-{""}) > 1 for v in issuer_labels.values()),
                issuer_count=None,
                limits="Examples are zero-based input indices. Extra rows repeat an exact listing key. "
                       "ISIN links use reported labels with a valid shape. Neither names, listed rows "
                       "nor matching identifiers establish a count of independent issuers.")


def proof():
    """Invented records only. Nothing from these cases belongs to an observed count."""
    tested = 0
    def check(ok):
        nonlocal tested
        if not ok:
            raise ValueError("listing identity boundary changed")
        tested += 1

    a = dict(source="invented", country="US", venue="TEST-A", symbol="BOX.A", kind="common",
             name="Example One", isin="AA0000000001", issuer_id="fiction:1", asof="2026-12-01",
             price="10.10", price_kind="close", currency="USD")
    key = identity(a)
    check(identity(dict(a, country=" us ", venue=" test-a ", symbol=" box.a ")) == key)
    for field, bad in (("country", "USA"), ("country", None), ("venue", " "), ("symbol", None),
                       ("symbol", 7), ("symbol", True), ("symbol", "AB\u200bCD"), ("symbol", "A\nB")):
        check(summarize([dict(a, **{field: bad})])["invalid_rows"] == 1)
    variants = ["BOX.A", "BOX.B", "BOX-A", "BOX A", "BOXA", "BOX/A", "007", "7", "００７", "ß", "SS"]
    check(len({identity(dict(a, symbol=v)) for v in variants}) == len(variants))
    check(identity(dict(a, symbol="e\u0301")) == identity(dict(a, symbol="é")))
    check(identity(dict(a, country="IL")) != key)
    check(identity(dict(a, venue="TEST-B")) != key)
    same = [a, dict(a, source="second", price="10.1000"), dict(a, isin=None, issuer_id=None)]
    summary = summarize(iter(same))
    check((summary["listings"], summary["duplicate_keys"], summary["duplicate_rows"]) == (1, 1, 2))
    check(not issue_keys(same))
    for changes, why in ((dict(name="Other"), "name_conflict"), (dict(isin="BB0000000002"), "isin_conflict"),
                         (dict(issuer_id="fiction:2"), "issuer_conflict"), (dict(kind="adr"), "kind_conflict"),
                         (dict(price="10.100000000000000000001"), "same_asof_price_conflict"),
                         (dict(currency="ILS", price="33.90"), "same_asof_currency_conflict"),
                         (dict(price_kind="holding", price="11"), "same_asof_mixed_price_kinds")):
        pair = [a, dict(a, **changes)]
        check(issue_keys(pair) == issue_keys(reversed(pair)) == {key: {why}})
        check(summarize(pair)["issues"][why] == 1)
    check(not issue_keys([a, dict(a, price="12", asof="2026-12-02")]))
    for change in (dict(asof=None), dict(asof="2026-02-30"), dict(price_kind="none"),
                   dict(currency=None), dict(price=12.0), dict(price="NaN"), dict(price="0")):
        pair = [a, dict(dict(a, price="11"), **change)]
        check(not issue_keys(pair) and summarize(pair)["uncomparable_price_rows"] == 1)
    b = dict(a, country="IL", venue="TEST-B", currency="ILS", price="33.90")
    cross = summarize([a, b, dict(b, symbol="OTHER")])
    check(cross["listings"] == 3 and cross["multi_venue_isins"] == 1 and cross["shared_isin_symbols"] == 1)
    check(cross["ambiguous_symbols"] == cross["issue_keys"] == 0 and cross["issuer_count"] is None)
    for label in ("BB0000000002", None, "bad"):
        ambiguous = summarize([a, dict(b, isin=label)])
        check(ambiguous["ambiguous_symbols"] == 1 and ambiguous["multi_venue_isins"] == 0)
    check(summarize([a, dict(b, issuer_id="fiction:2")])["isin_issuer_disagreements"] == 1)
    check(summarize([a, b, dict(b, isin="BB0000000002")])["ambiguous_symbols"] == 1)
    check(summarize([])["issuer_count"] is None)
    return dict(checks=tested, decision="Keep one listing key per country, venue and local symbol. "
                "Report conflict holds separately from repeated observations.",
                disproof="Three venue and symbol combinations can share one reported ISIN. "
                         "A reused local symbol can also carry conflicting or missing identifiers.",
                next_test="Reconcile disputed listing and issuer labels against their original source metadata.",
                limits="Only fictional inputs. No issuer count, price conversion or market inference.")
