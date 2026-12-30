"""PIP-470 phase 5. Two booked BNB sales and isolated in-memory receipt tests."""

from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import csv
import io
import json
import runpy


LAB = Path(__file__).resolve().parents[3]
ACCOUNT = ("window", "signal", "execution", "micro")
DECISION = "2026-08-14T00:00Z"
SOURCE = {
    "kucoin": ("relay128/ideas/Sales.csv", "ec03c53e758fe0e4b64aa0582836aef7e49e5b9f831968fe38f7ca7926bba40f"),
    "binance": ("live33/ideas/Sales.csv", "8dfc16e99398660b1169ae42c9a47f1a8448a5fefff9f717b1ae3c96370c66b9"),
}


def require(ok, detail):
    if not ok:
        raise ValueError(f"PIP-470 BNB identity mismatch: {detail}")


def witness(signal):
    path, digest = SOURCE[signal]
    with (LAB / path).open("rb") as stream:
        raw = stream.read(131072)
    require(len(raw) < 131072 and sha256(raw).hexdigest() == digest, path)
    selected, = (r for r in csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
                 if r["window"] == "full" and r["micro"] == "0" and r["decision"] == DECISION
                 and r["symbol"] == "BNB" and r.get("signal", r.get("feed")) == signal
                 and r.get("execution", r.get("feed")) == "kucoin")
    row = dict(selected, signal=signal, execution="kucoin")
    row.pop("feed", None)
    # The diagonal file omits hours. Only a scheduled time exit can confirm H this way.
    hours = row.setdefault("hours", "24")
    require(row["reason"] == "time" and datetime.fromisoformat(row["exit"]) ==
            datetime.fromisoformat(row["entry"]) + timedelta(hours=int(hours)), "timed exit")
    return row


def verify():
    # Load the actual receipt function only. The pricing and sealing entry points stay idle.
    cross = runpy.run_path(str(Path(__file__).resolve().parents[1] / "cross.py"))
    fingerprint, fields = cross["fingerprint"], cross["SOLD"]
    require(set(fields).isdisjoint(ACCOUNT), "unexpected account field")
    left, right = witness("kucoin"), witness("binance")
    require((left["hours"], right["hours"]) == ("24", "72"), "scheduled duration")
    require(all(left[f] == right[f] for f in ("decision", "symbol", "entry", "units", "buy", "debit", "cap")),
            "matched entry")
    require(set(left) == set(right) == set(ACCOUNT) | set(fields), "receipt fields")

    def key(row):
        return tuple(row[name] for name in ACCOUNT)

    def fp(row):
        return fingerprint([row], fields)

    receipts = {key(row): fp(row) for row in (left, right)}
    require(len(receipts) == len(set(receipts.values())) == 2, "different accounts and exits")
    results = []
    for source, other in ((left, right), (right, left)):
        baseline = receipts[key(source)]
        changed = {"hours": other["hours"], "exit": other["exit"], "settled": other["settled"],
                   "cap": "0.6199", "debit": str(Decimal(source["debit"]) + Decimal("0.000000000001"))}
        for field, value in changed.items():
            test = dict(source, **{field: value})
            require(key(test) == key(source) and fp(test) != baseline, ("missed field", field))
        equivalent = dict(source, units="1e-3", debit=source["debit"] + "00")
        require(fp(equivalent) == baseline, "equivalent numeric notation")
        relabel = {"window": "restart", "signal": other["signal"], "execution": "binance", "micro": "200"}
        for field, value in relabel.items():
            test = dict(source, **{field: value})
            # A key change alone does not affect SOLD. Match the full account key first.
            require(key(test) != key(source) and fp(test) == baseline, ("scope", field))
            require(receipts.get(key(test)) != fp(test), ("incorrect account accepted", field))
        require(fp(source) == baseline, "original row changed")
        results.append({"account": list(key(source)), "hours": source["hours"], "exit": source["exit"],
                        "detected_value_changes": list(changed), "equivalent_notation_equal": True,
                        "account_changes_detected_only_with_key": list(relabel)})
    return {"decision": DECISION, "symbol": "BNB", "units": left["units"], "account_key": list(ACCOUNT),
            "cases": results, "field_changes_detected": 10, "key_changes_rejected": 8,
            "notation_checks": 2, "row_fingerprint_includes_account": False, "fresh_sales": 0}


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
