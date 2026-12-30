"""Read-only chronology report for the saved first samples. No collection."""
from collections import Counter
import csv
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction
import json
from pathlib import Path
import re

WORLD = Path(__file__).resolve().parents[2]


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def stamp(value):
    if not value.endswith(("Z", "+00:00")) or "T" not in value:
        raise ValueError("UTC receipt required")
    return datetime.fromisoformat(value)


def normalize(folder, market, raw=None):
    files = [folder / name for name in ("source.json", "rows.jsonl")]
    source = read(files[0])
    stamp(source["retrieved_utc"])
    dates, kinds, populated = Counter(), Counter(), Counter()
    n, absent, withheld = 0, 0, 0
    seen = set()
    with files[1].open("r", encoding="utf-8") as rows:
        for line in rows:
            row = json.loads(line)
            if row["country"] != market:
                continue
            n += 1
            effective = row["asof"]
            if effective is not None and date.fromisoformat(effective).isoformat() != effective:
                raise ValueError("Invalid effective date")
            dates[effective or "undated"] += 1
            if raw is not None:
                if row["symbol"] in seen:
                    raise ValueError("TW date comparison duplicated")
                seen.add(row["symbol"])
                day, close = raw[row["symbol"]]
                absent += int(not close)
                withheld += int(bool(close) and row["price"] is None)
                if effective != day or row.get("prior") is not None or row.get("prior_asof") is not None:
                    raise ValueError("TW date or prior lacks support")
                if row["price"] is None and (row["price_kind"] != "none" or (close and row["currency"] is not None)):
                    raise ValueError("Unexplained omitted TW close")
                if row["price"] is not None and (
                    not close or row["currency"] != "TWD" or row["price_kind"] != "close"
                    or Fraction(row["price"]) != Fraction(close)
                ):
                    raise ValueError("TW close differs from supplied column")
            kinds[row["price_kind"]] += 1
            for field in ("price", "prior", "prior_asof", "volume"):
                populated[field] += int(row.get(field) is not None)
    result = {"availability": source["status"], "retrieved_utc": source["retrieved_utc"],
              "source_asof": source["asof"], "rows_in_market": n, "effective_dates": dict(dates),
              "price_kinds": dict(kinds), "non_null": dict(populated)}
    if raw is not None:
        if seen != set(raw):
            raise ValueError("TW rows missing from date comparison")
        result["retained_blank_cases"] = absent
        result["unit_withheld"] = withheld
    return result


def taiwan(folder):
    first = read(folder / "twse/request.json")
    diag = folder / "twse/diagnostic"
    second = read(diag / "request.json")
    times = [stamp(item[field]) for item in (first, second) for field in ("requested_utc", "retrieved_utc")]
    if times != sorted(times) or [first["status"], second["status"]] != ["unavailable", "captured"]:
        raise ValueError("TW attempt chronology changed")
    raw = {}
    blank_with_change = 0
    with (diag / "bulk.bin").open("r", encoding="utf-8-sig", newline="") as f:
        source = csv.reader(f, strict=True)
        if next(source) != "日期,證券代號,證券名稱,成交股數,成交金額,開盤價,最高價,最低價,收盤價,漲跌價差,成交筆數".split(","):
            raise ValueError("TW heading changed")
        for line in source:
            if len(line) != 11 or not re.fullmatch(r"[0-9]{7}", line[0]) or line[1] in raw:
                raise ValueError("TW row layout, date or identity changed")
            code = line[0]
            day = date(1911 + int(code[:3]), int(code[3:5]), int(code[5:]))
            if line[8] and Fraction(line[8]) <= 0:
                raise ValueError("TW nonpositive close")
            blank_with_change += int(not line[8] and bool(line[9]))
            raw[line[1]] = day.isoformat(), line[8]
    observation = normalize(folder, "TW", raw)
    if stamp(observation["retrieved_utc"]) != times[-1] or set(observation["effective_dates"]) != {observation["source_asof"]}:
        raise ValueError("TW normalization dates require reconciliation")
    local = times[-1].astimezone(timezone(timedelta(hours=8)))
    age = (local.date() - date.fromisoformat(observation["source_asof"])).days
    if age != read(folder / "source.json")["age_calendar_days_taipei"]:
        raise ValueError("TW calendar age requires reconciliation")
    return {"first_status": first["status"], "first_ended_utc": first["retrieved_utc"],
            "diagnostic_ended_utc": second["retrieved_utc"],
            "local_receipt": local.isoformat(), "calendar_age_days": age,
            "raw_dates": dict(Counter(day for day, _ in raw.values())),
            "blank_closes": sum(not close for _, close in raw.values()),
            "blank_closes_with_change": blank_with_change,
            "publication_instant": None, "exchange_close_instant": None,
            "normalized": observation}


def verify():
    us, tw = (WORLD / team / "first" for team in ("dataset", "execution"))
    folder = us / "inputs"
    receipt = {key: read(folder / f"{key}.receipt.json") for key in ("nasdaq", "sec")}
    for item in receipt.values():
        if item["outcome"] != "received" or stamp(item["started_utc"]) > stamp(item["retrieved_utc"]):
            raise ValueError("US receipt chronology changed")
    if stamp(receipt["nasdaq"]["retrieved_utc"]) > stamp(receipt["sec"]["started_utc"]):
        raise ValueError("Directory and association requests no longer sequential")
    lines = (folder / "nasdaq.txt").read_text(encoding="utf-8").splitlines()
    match = re.fullmatch(r"File Creation Time: ([0-9]{10}:[0-9]{2})[|]+", lines[-1])
    if not match:
        raise ValueError("Inspect any new footer or explicit timezone")
    creation = datetime.strptime(match[1], "%m%d%Y%H:%M")
    if lines[0].split("|") != ["Symbol", "Security Name", "Market Category", "Test Issue",
                              "Financial Status", "Round Lot Size", "ETF", "NextShares"]:
        raise ValueError("Review changed directory metadata")
    sec = read(folder / "sec.json")
    if set(sec) != {"fields", "data"} or sec["fields"] != ["cik", "name", "ticker", "exchange"]:
        raise ValueError("Review changed association metadata")
    observation = normalize(us, "US")
    if any(observation["non_null"].values()) or set(observation["price_kinds"]) - {"none"}:
        raise ValueError("US identifiers do not establish market data")
    source = read(us / "source.json")
    if (source.get("nasdaq_created_local") != creation.isoformat(timespec="minutes")
        or source["asof"] is not None or set(observation["effective_dates"]) != {"undated"}
        or stamp(source["retrieved_utc"]) != stamp(receipt["sec"]["retrieved_utc"])):
        raise ValueError("US dates or UTC receipts require reconciliation")
    delta = stamp(receipt["sec"]["retrieved_utc"]) - stamp(receipt["nasdaq"]["retrieved_utc"])
    return {"US": {"received_utc": {key: item["retrieved_utc"] for key, item in receipt.items()},
                   "receipt_gap_microseconds": delta // datetime.resolution,
                   "directory_creation_unzoned": creation.isoformat(timespec="minutes"),
                   "association_effective_date": None, "exchange_close_instant": None,
                   "normalized": observation},
            "TW": taiwan(tw)}


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
