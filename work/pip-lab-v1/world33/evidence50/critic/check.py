"""Read-only counts on normalized input rows. No prices, flags or dates inferred."""
from collections import Counter
from datetime import date


KEYS = ("rows", "valued", "market", "dated_market", "older_than_7_days",
        "holding", "reference", "investable_verified")


def day(value):
    if type(value) is not str or len(value) != 10:
        return None
    try:
        result = date.fromisoformat(value)
    except ValueError:
        return None
    return result if result.isoformat() == value else None


def positive_text(value):
    if type(value) is not str or not value.isascii():
        return False
    whole, dot, fraction = value.partition(".")
    return (whole.isdigit() and (not dot or fraction.isdigit())
            and any(c in "123456789" for c in value))


def currency_shape(value):
    return type(value) is str and len(value) == 3 and all("A" <= c <= "Z" for c in value)


def audit(rows, source, asof):
    """Raw observations, including conflicts. The caller supplies the cutoff date."""
    cutoff = day(asof)
    if cutoff is None:
        raise ValueError("exact calendar cutoff required")
    totals = dict.fromkeys(KEYS, 0)
    gaps = Counter()
    ages = {kind: dict(dated=0, older_than_7_days=0, future=0, invalid_or_missing=0)
            for kind in ("holding", "reference")}
    name = source.get("source")
    allowed = source.get("status") in ("ok", "partial") and type(name) is str and bool(name)
    for row in rows:
        totals["rows"] += 1
        if not allowed or type(row) is not dict or row.get("source") != name:
            gaps["unavailable_or_mismatched_source"] += 1
            continue
        kind = row.get("price_kind")
        if kind not in ("close", "delayed", "holding", "reference"):
            gaps["unsupported_kind"] += 1
            continue
        if not positive_text(row.get("price")) or not currency_shape(row.get("currency")):
            gaps["missing_or_invalid_amount_or_currency"] += 1
            continue
        totals["valued"] += 1
        stamp = day(row.get("asof"))
        if kind in ("holding", "reference"):
            totals[kind] += 1
            if stamp is None:
                ages[kind]["invalid_or_missing"] += 1
            elif stamp > cutoff:
                ages[kind]["future"] += 1
            else:
                ages[kind]["dated"] += 1
                ages[kind]["older_than_7_days"] += int((cutoff - stamp).days > 7)
            continue
        totals["market"] += 1
        if stamp is None or stamp > cutoff:
            gaps["invalid_or_missing_day" if stamp is None else "future_day"] += 1
            continue
        totals["dated_market"] += 1
        totals["older_than_7_days"] += int((cutoff - stamp).days > 7)
        prior_day = day(row.get("prior_asof"))
        if not positive_text(row.get("prior")) or not prior_day or prior_day >= stamp:
            gaps["no_earlier_dated_prior"] += 1
        if row.get("volume") is None:
            gaps["no_volume_field_value"] += 1
    if totals["valued"] != totals["market"] + totals["holding"] + totals["reference"]:
        raise AssertionError("price groups overlap")
    return dict(totals, gaps=dict(gaps), nonmarket_age=ages, partial_source=source.get("status") == "partial",
                receipt_count_matches=(type(source.get("rows")) is int and
                                       source["rows"] == totals["rows"]))


def proof():
    """Fictional classifications only. Never add a test row to an observed count."""
    asof = "2026-12-30"
    base = dict(source="example", country="IL", venue="example", symbol="A",
                kind="common", price="0.01", currency="ILS", price_kind="close",
                asof=asof, volume=None, prior=None, prior_asof=None)
    receipt = dict(source="example", status="ok", rows=1)
    tested = []

    def verify(label, actual, expected):
        if any(actual[k] != v for k, v in expected.items()) or actual["investable_verified"] != 0:
            raise AssertionError(label)
        tested.append(label)

    for label, stamp, dated, old in (
            ("same day", asof, 1, 0), ("seven days", "2026-12-23", 1, 0),
            ("eight days", "2026-12-22", 1, 1), ("future", "2026-12-31", 0, 0),
            ("missing", None, 0, 0), ("bad day", "2026-02-30", 0, 0),
            ("week date", "2026-W52-3", 0, 0), ("compact", "20261230", 0, 0)):
        x = audit([base | dict(asof=stamp)], receipt, asof)
        verify(label, x, dict(valued=1, market=1, dated_market=dated, older_than_7_days=old))
    for status, accepted in (("partial", 1), ("unavailable", 0), ("unknown", 0)):
        verify(status, audit([base], receipt | dict(status=status), asof),
               dict(rows=1, valued=accepted, market=accepted, partial_source=status == "partial"))
    for i, change in enumerate([dict(price=p) for p in
                               (None, 1, True, "0.00", "-1", "1e1", " .5", "1.", "12,34", "NaN", "١٢")] +
                              [dict(currency=c) for c in (None, "GBp", "IL", "USD ", "US1")] +
                              [dict(source="other"), dict(price_kind="none")]):
        verify("invalid "+str(i), audit([base | change], receipt, asof), dict(rows=1, valued=0))
    # A reported fund position cannot turn into exchange volume or an exchange mark.
    rivals = [base, base | dict(price="2", price_kind="delayed"),
              base | dict(price_kind="holding", currency="USD", shares_held=10000),
              base | dict(price_kind="reference", weight="0.5")]
    mixed = audit(rivals, receipt | dict(status="partial", rows=4), asof)
    verify("same listing, conflicting values", mixed,
           dict(rows=4, valued=4, market=2, dated_market=2, holding=1, reference=1))
    verify("shares held", mixed, dict(gaps=dict(no_volume_field_value=2, no_earlier_dated_prior=2)))
    for kind in ("holding", "reference"):
        rows = [base | dict(price_kind=kind, asof=stamp) for stamp in
                ("2026-12-22", "2026-12-23", None, "2026-12-31")]
        result = audit(rows, receipt | dict(rows=4), asof)
        verify(kind+" ages", result, dict(valued=4, market=0, dated_market=0, older_than_7_days=0))
        if result["nonmarket_age"][kind] != dict(dated=2, older_than_7_days=1, future=1, invalid_or_missing=1):
            raise AssertionError(kind)
    verify("empty source", audit([], receipt | dict(status="unavailable", rows=0), asof),
           dict(rows=0, valued=0, market=0, receipt_count_matches=True))
    return dict(checks=len(tested), synthetic=True, investable_verified=0,
                decision="Keep row counts and source limits visible. A positive market mark cannot establish investability.",
                disproof="Four values for one fictional listing include a fund holding, a reference and two conflicting market marks. These do not establish four stocks or any current executable quote.",
                next_test="Confirm currency and major-unit scaling from source evidence, trading volume in shares and comparable prior prices. Calendar age alone cannot prove timeliness.")
