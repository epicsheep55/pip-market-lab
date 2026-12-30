"""When was a sale actually quoted? Only immutable public research projections."""
import csv
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parents[3]
SOURCES = {
    "steps/diagnosis/Rows.json": "0869eaee92e8429bfbf28b3c32b4ec57aa177cd54e16dc0b86836725219a4528",
    "steps/impact/Rows.json": "815a4b5e9fa0ed60862216cc965f99b38c9c84da858949e1c50ac8e323f8a4c1",
    "execution/round25/Contract.md": "82d4eed3ed6520990504c8710c733083818f320e264ce1fdb0a6898922175063",
    "execution/round27/Contract.md": "1136d3183c058fdcd4233b5c5ed8699e85c0c84164ab287a5b6bbba0fd8603e0",
    "source/Plan.md": "c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
    "source/Sales.csv": "36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2",
    "continuation/Plan.md": "b8eb685653aa86ac6fb14bdd700f8ba411c6be65bffb30272cc24be207a69afa",
}


def _read(name):
    raw = (BASE / name).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCES[name]:
        raise ValueError("Retained document changed: " + name)
    return raw.decode("utf-8")


def _clocks(rows):
    """A diagnosis of these two frozen projections, not a receipt validator."""
    migrations = sale_labels = 0
    for row in rows:
        clocks = {k for k in row if k == "at" or k.endswith("_at")}
        if (clocks != {"at", "migration_at"} or any(k in row for k in ("buy","sale","receipts"))
                or any(isinstance(v, (dict, list)) for v in row.values())):
            raise ValueError("New evidence shape requires review")
        if type(row["at"]) not in (int, float) or row["at"] <= 0:
            raise ValueError("Missing scan epoch")
        stamp = row["migration_at"]
        if stamp is not None:
            if type(stamp) not in (int, float) or not 0 < stamp <= row["at"]:
                raise ValueError("Unexpected migration clock")
            migrations += 1
        sale_labels += row.get("side") == "sale"
    return dict(scans=len(rows), migration_timestamps=migrations,
                sale_side_labels=sale_labels if all("side" in r for r in rows) else None,
                dated_sale_receipts=0)


def _model(rows):
    """Compare only the two existing full-calendar KuCoin policies at base cost."""
    pairs = {}
    for r in rows:
        if (r["window"], r["signal"], r["execution"], r["micro"]) != ("full","kucoin","kucoin","0"):
            continue
        d, e, x = map(datetime.fromisoformat, (r["decision"],r["entry"],r["exit"]))
        if d + timedelta(hours=1) != e or x < e:
            raise ValueError("Unexpected historical model timing")
        key = r["decision"], r["symbol"], r["entry"]
        branches = pairs.setdefault(key, {})
        if r["mode"] in branches or r["mode"] not in ("daily","continuation"):
            raise ValueError("Ambiguous model branch")
        branches[r["mode"]] = r["exit"]
    common = {k:v for k,v in pairs.items() if len(v) == 2}
    changes = sorted(k for k,v in common.items() if v["daily"] != v["continuation"])
    if not changes:
        raise ValueError("No distinct exit in matched examples")
    decision, symbol, entry = changes[0]
    return dict(shared_decision_and_entry=len(common), different_exit_times=len(changes),
                first_difference_utc=dict(decision=decision, symbol=symbol, entry=entry,
                                          **common[changes[0]]))


def proof():
    for name, terms in (
        ("execution/round25/Contract.md", ("review epoch", "migration_at")),
        ("execution/round27/Contract.md", ("requested_at","received_at",
             "Sale request cannot precede purchase receipt", "sale_received_at")),
        ("source/Plan.md", ("hypothetical purchases, sales", "one-day and longer exits")),
        ("continuation/Plan.md", ("Propose the first sale at entry +24h", "another 24h only if")),
    ):
        text = _read(name)
        if not all(term in text for term in terms):
            raise ValueError("Review timestamp definitions")
    return dict(
        diagnosis=_clocks(json.loads(_read("steps/diagnosis/Rows.json"))),
        impact=_clocks(json.loads(_read("steps/impact/Rows.json"))),
        historical_kucoin_full_base=_model(csv.DictReader(_read("source/Sales.csv").splitlines())),
        finding="Scan and migration times cannot date a later sale. A model schedules an exit. "
                "The original sale request and receipt need their own recorded times.",
    )
