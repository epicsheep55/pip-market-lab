"""PIP-531. Offline adversarial fixtures. Never count these as observations."""
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
import json
import re


def calendar_day(value):
    if type(value) is not str or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("effective_date")
    return date.fromisoformat(value)


def utc(value):
    # Refuse excess precision rather than let datetime silently truncate it.
    if type(value) is not str or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,6})?)?(Z|\+00:00)", value
    ):
        raise ValueError("utc_stamp")
    return datetime.fromisoformat(value)


def positive(value):
    if type(value) is not str or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", value):
        raise ValueError("decimal")
    amount = Fraction(value)
    if amount <= 0:
        raise ValueError("nonpositive")
    return amount


def clock_limit(row, receipt, offset):
    """Calendar bound only. Offset in minutes at retrieval must be supplied."""
    try:
        retrieved = utc(receipt["retrieved_utc"])
        effective = calendar_day(row["asof"]) if row["asof"] is not None else None
        document = calendar_day(receipt["asof"]) if receipt["asof"] is not None else None
    except (ValueError, KeyError):
        return "bad_clock"
    if effective is None:
        return "undated"
    if type(offset) is not int or not -720 <= offset <= 840:
        return "offset_unknown"
    local = retrieved.astimezone(timezone(timedelta(minutes=offset)))
    if local.date() < effective:
        return "future_local"
    if document is not None and document != effective:
        return "document_date_differs"
    if local.date() > effective:
        return "older_date"
    return "same_date"


def compare(row, receipt, offset, evidence):
    """Conservative close-to-close test. Its evidence is separate from the row.

    An unsupported comparison leaves the source observation intact. A document
    date conflict requires explanation. It is not necessarily an adapter error.
    """
    if row.get("source") != receipt.get("source") or receipt.get("status") == "unavailable":
        return "source"
    bound = clock_limit(row, receipt, offset)
    if bound not in ("same_date", "older_date"):
        return bound
    if row.get("price_kind") != "close":
        return "not_close"
    if any(row.get(key) is None for key in ("price", "prior", "prior_asof")):
        return "incomplete_pair"
    try:
        if calendar_day(row["prior_asof"]) >= calendar_day(row["asof"]):
            return "date_order"
        amounts = [positive(row[key]) for key in ("price", "prior")]
    except ValueError:
        return "bad_number_or_date"
    if not evidence or evidence.get("previous_session") != row["prior_asof"]:
        return "prior_unverified"
    # Deliberately small fixture dictionary. An ISO code alone cannot select a scale.
    scales = {"agora_per_share": ("ILS", 100), "ILS_per_share": ("ILS", 1),
              "USD_per_share": ("USD", 1), "cents_USD_per_share": ("USD", 100)}
    legs = [evidence.get(key, {}) for key in ("now", "then")]
    for leg, amount, day in zip(legs, amounts, (row["asof"], row["prior_asof"])):
        if not leg or any(not row.get(k) or row[k] != leg.get(k)
                          for k in ("source", "country", "venue", "symbol", "currency")):
            return "identity"
        if leg.get("asof") != day or leg.get("kind") != "close":
            return "observation"
        if leg.get("unit") not in scales:
            return "unit"
        code, divisor = scales[leg["unit"]]
        try:
            if code != row["currency"] or positive(leg.get("raw")) / divisor != amount:
                return "conversion"
        except ValueError:
            return "bad_raw"
    if any(not legs[0].get(k) or legs[0][k] != legs[1].get(k)
           for k in ("series", "class", "basis", "unit")):
        return "series"
    if evidence.get("volume_basis") != "shares_traded" and row.get("volume") is not None:
        return "volume"
    try:
        stamps = [utc(leg.get("published_utc")) for leg in legs]
    except ValueError:
        return "publication_unknown"
    if not stamps[1] < stamps[0] <= utc(receipt["retrieved_utc"]):
        return "publication_order"
    for leg in legs:
        bound = clock_limit(leg, dict(retrieved_utc=leg["published_utc"], asof=None),
                            leg.get("published_offset_minutes"))
        if bound not in ("same_date", "older_date"):
            return "publication_day"
    return "supported_pair"


def verify():
    row = dict(source="fiction", country="IL", venue="TEST", symbol="001", name="Synthetic",
               kind="common", asof="2026-12-30", prior_asof="2026-12-29", currency="ILS",
               price="12.60", prior="12", price_kind="close", volume=0)
    receipt = dict(source="fiction", status="ok", rows=1, asof=row["asof"],
                   retrieved_utc="2026-12-30T15:30:00Z")
    leg = dict(source="fiction", country="IL", venue="TEST", symbol="001", currency="ILS",
               kind="close", series="series1", basis="unadjusted", unit="agora_per_share",
               published_offset_minutes=120,
               **{"class": "A"})
    evidence = dict(previous_session=row["prior_asof"], volume_basis="shares_traded",
                    now=dict(leg, asof=row["asof"], raw="1260", published_utc="2026-12-30T15:00:00Z"),
                    then=dict(leg, asof=row["prior_asof"], raw="1200", published_utc="2026-12-29T15:00:00Z"))
    counts = Counter()

    def check(group, actual, expected):
        if actual != expected:
            raise AssertionError((group, actual, expected))
        counts[group] += 1

    def case(group, expected, /, *, edit=None, source=None, proof=None, now=None, then=None):
        ev = dict(evidence, **(proof or {}))
        for key, changes in (("now", now), ("then", then)):
            if changes is not None:
                ev[key] = dict(ev[key], **changes)
        check(group, compare(dict(row, **(edit or {})), dict(receipt, **(source or {})), 120, ev), expected)

    case("supported", "supported_pair")
    case("supported", "supported_pair", source={"retrieved_utc": "2027-01-02T00:10:00+00:00"})
    for offset, stamp, day, expected in (
        (120, "2026-12-30T21:59:59Z", "2026-12-31", "future_local"),
        (120, "2026-12-30T22:00:00Z", "2026-12-31", "same_date"),
        (180, "2026-06-30T20:59:59Z", "2026-07-01", "future_local"),
        (180, "2026-06-30T21:00:00Z", "2026-07-01", "same_date"),
        (-300, "2027-01-01T04:59:59Z", "2027-01-01", "future_local"),
        (-300, "2027-01-01T05:00:00Z", "2027-01-01", "same_date"),
        (120, "2027-01-01T05:00:00Z", "2026-12-30", "older_date"),
        (None, "2026-12-30T22:30:00Z", "2026-12-31", "offset_unknown"),
    ):
        check("calendar_bound", clock_limit(dict(row, asof=day),
              dict(receipt, asof=day, retrieved_utc=stamp), offset), expected)
    for stamp in ("2026-12-30", "2026-12-30T15:30:00", "2026-12-30T15:30:00-00:00",
                  "2026-12-30T17:30:00+02:00", "2026-02-29T00:00:00Z", None):
        case("clock_refused", "bad_clock", source={"retrieved_utc": stamp})
    case("clock_refused", "undated", edit={"asof": None})
    case("clock_refused", "document_date_differs", source={"asof": "2026-12-29"})
    case("clock_refused", "future_local", edit={"asof": "2026-12-31"})
    case("clock_refused", "publication_order", now={"published_utc": "2026-12-30T15:30:01Z"})
    case("clock_refused", "publication_day", then={"published_utc": "2026-12-28T15:30:00Z"})
    case("clock_refused", "publication_unknown", now={"published_utc": "2026-12-30T15:30:00.0000001Z"})
    case("clock_refused", "publication_unknown", now={"published_utc": None})
    for bad in (0, True, 1.2, "0", "0.00", "-1", " 12.6", "1e1", "NaN", "Inf", "12,60", "１２"):
        for key in ("price", "prior"):
            case("amount_refused", "bad_number_or_date", edit={key: bad})
    for edit in ({"price": "1260"}, {"prior": "1200"}, {"price": "0.126"}, {"prior": "0.12"}):
        case("unit_refused", "conversion", edit=edit)
    case("unit_refused", "unit", now={"unit": None})
    case("unit_refused", "conversion", now={"unit": "USD_per_share", "raw": "12.60"})
    case("unit_refused", "series", then={"unit": "ILS_per_share", "raw": "12"})
    case("unit_refused", "volume", proof={"volume_basis": "fund_shares_held"})
    case("unit_refused", "volume", proof={"volume_basis": "weight"})
    for key in ("prior", "price", "prior_asof"):
        case("pair_refused", "incomplete_pair", edit={key: None})
    for day in ("2026-12-30", "2026-12-31"):
        case("pair_refused", "date_order", edit={"prior_asof": day})
    case("pair_refused", "bad_number_or_date", edit={"prior_asof": "2026-02-30"})
    case("pair_refused", "prior_unverified", proof={"previous_session": "2026-12-28"})
    check("pair_refused", compare(row, receipt, 120, None), "prior_unverified")
    for key in ("source", "country", "venue", "symbol", "currency"):
        case("pair_refused", "identity", then={key: "OTHER"})
    for key in ("series", "basis", "class"):
        case("pair_refused", "series", then={key: "OTHER"})
    case("pair_refused", "observation", then={"asof": "2026-12-28"})
    case("pair_refused", "observation", then={"kind": "holding"})
    case("pair_refused", "source", source={"source": "other"})
    case("pair_refused", "source", source={"status": "unavailable"})
    for kind in ("none", "holding", "reference", "delayed"):
        case("claim_refused", "not_close", edit={"price_kind": kind})
    return {"synthetic_only": True, "cases": sum(counts.values()), "checks": dict(counts)}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
