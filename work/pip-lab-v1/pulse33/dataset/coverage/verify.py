"""Offline eligibility controls for venue documentation. No capture or access logic."""
from datetime import datetime, date
from hashlib import sha256
import json
from pathlib import Path


_REQUIRED = ("primary", "documented", "anonymous", "free", "permitted_use", "asset_bound",
             "explicit_event_clock")
_HERE = Path(__file__).resolve().parent
_HISTORY = _HERE.parents[2] / "world33/dataset/history"
_ISSUERS = {"AAPL": "0000320193", "NVDA": "0001045810", "MSFT": "0000789019"}


def admissible(facts):
    """Evaluate positively established facts only, never a source URL by itself."""
    if (type(facts) is not dict or facts.keys() != set(_REQUIRED) | {"timing", "delay_seconds"}
            or any(facts[k] is not True for k in _REQUIRED)):
        return False
    seconds = facts["delay_seconds"]
    if type(seconds) is not int or type(facts["timing"]) is not str:
        return False
    return ((facts["timing"] == "intraday" and seconds == 0)
            or (facts["timing"] == "delayed" and seconds > 0))


def _pulse_day_candidate(facts, status, session, pulse_day):
    """Necessary date check for this active-session sample. No proof of exact delay."""
    return status == 200 and session == pulse_day and admissible(facts)


def history():
    raw = (_HISTORY / "source.json").read_bytes()
    if sha256(raw).hexdigest() != "a066827d2997027091048af278243cc4d471352adccc3b29c7de5575b06cdf58":
        raise ValueError("prior source changed")
    meta = json.loads(raw)
    receipt = meta["archive_receipt"]
    day = date(2026, 12, 30)
    if receipt["http"] != 200 or datetime.fromisoformat(receipt["retrieved_utc"]).date() != day:
        raise ValueError("transfer date")

    def retained(name):
        content = (_HISTORY / name).read_bytes()
        if sha256(content).hexdigest() != meta["hashes"][name]:
            raise ValueError("prior projection changed")
        for line in content.splitlines():
            yield json.loads(line)

    selected = [r for r in retained("rows.jsonl") if r["symbol"] in _ISSUERS]
    projected = [r for r in retained("projection.jsonl") if r[3] in _ISSUERS]
    audit = []
    for symbol, issuer in _ISSUERS.items():
        row, = [r for r in selected if r["symbol"] == symbol]
        raw_rows = [r for r in projected if r[3] == symbol]
        latest = max(r[1] for r in raw_rows)
        record, = [r for r in raw_rows if r[1] == latest]
        settlement = datetime.strptime(latest, "%Y%m%d").date()
        reference = date.fromisoformat(meta["calendar_previous"][settlement.isoformat()])
        if not (row["issuer_id"] == "sec:cik:" + issuer and row["venue"] == "XNAS"
                and row["country"] == "US" and row["source"] == "sec_ftd"
                and row["price_kind"] == "reference" and row["price"] is not None
                and row["date_basis"] == "inferred_previous_us_session"
                and row["asof"] == reference.isoformat() and row["settlement_date"] == settlement.isoformat()
                and row["input_line"] == record[0] and row["price"] == record[5]
                and {r[2] for r in raw_rows} == {row["security_ordinal"]}):
            raise ValueError("retained identity or latest session")
        # Grant even the strongest other assumptions here to isolate a failure
        # on timing alone. These are negative controls, not permission claims.
        hypothetical = dict.fromkeys(_REQUIRED, True)
        hypothetical.update(timing="delayed", delay_seconds=900)
        age = (day-reference).days
        if (len(raw_rows) != 9 or age != 33
                or not _pulse_day_candidate(hypothetical, receipt["http"], day, day)
                or _pulse_day_candidate(hypothetical, receipt["http"], reference, day)):
            raise ValueError("stale accepted")
        audit.append(dict(symbol=symbol, historical_rows=len(raw_rows),
                          settlement=settlement.isoformat(), inferred_session=reference.isoformat(),
                          age_calendar_days=age, published_utc=None, decision="historical_only"))
    return dict(reference_day=day.isoformat(), previous_http=receipt["http"],
                previous_received_utc=receipt["retrieved_utc"], rows=audit, approved=0)


def check():
    first = json.loads(Path(__file__).with_name("First.json").read_bytes())
    datetime.strptime(first["checked_utc"], "%Y-%m-%dT%H:%M:%SZ")
    if (first["http_status"] != 302 or first["document_read"] is not False
            or first["approved"] is not False or first["redirect_followed"] is not False
            or any(first[k] != 0 for k in ("retries", "quote_requests", "market_observations"))):
        raise ValueError("receipt")
    positive = dict.fromkeys(_REQUIRED, True)
    positive.update(timing="delayed", delay_seconds=900)
    controls = [positive, dict(positive, timing="intraday", delay_seconds=0)]
    failures = [None, {}, first, dict(positive, extra=True)]
    for key in _REQUIRED:
        failures.append({k:v for k, v in positive.items() if k != key})
        failures.extend(dict(positive, **{key: value}) for value in (False, None, 1, "yes"))
    for basis, delay in (("historical", 900), ("latest", 900), ("intraday", 900),
                         ("delayed", 0), ("delayed", -1), ("delayed", True),
                         ("intraday", False), ("delayed", None), ("delayed", "900")):
        failures.append(dict(positive, timing=basis, delay_seconds=delay))
    if not all(map(admissible, controls)) or any(map(admissible, failures)):
        raise ValueError("eligibility test failed")
    old = history()
    if old != json.loads((_HERE / "History.json").read_bytes()):
        raise ValueError("historical audit changed")
    return dict(approved_sources=0, market_observations=0, historical_excluded=len(old["rows"]),
                projected_rows=sum(r["historical_rows"] for r in old["rows"]),
                synthetic_positive=len(controls), synthetic_rejected=len(failures))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
