"""Separate month-16 cash and marked values without inventing an earlier sale."""
import csv
import io
import json
import sys
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
ORIGIN = HERE.parents[2] / "pulse33" / "robustness"


def checked(path, expected):
    blob = path.read_bytes()
    assert sha256(blob).hexdigest() == expected, path.name
    return blob


def cents(value):
    return format(value, ".2f")


def inspect():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    pinned = json.loads(checked(ORIGIN / "Freeze.json",
        "a6ca015c4e5f801d52fded840ed8aec5e2a71b1da5120dd57c91004b78185c4c"))
    for name in ("Plan.md", "replay.py"):
        checked(ORIGIN / name, pinned["pulse33/robustness/" + name])
    months = checked(ORIGIN / "Months.csv",
        "6a2fe5361a1a1ef39f95a0e78471e09fe68c2f4ff43ad5a6295eaef556624d71")
    rows = list(csv.DictReader(io.StringIO(months.decode("ascii"))))
    ledger = list(csv.DictReader(io.StringIO((HERE / "Cases.csv").read_text("ascii"))))
    checks = []
    for record in ledger:
        if record["market"] != "crypto":
            continue
        key = (record["period"], record["fee"], record["rule"])
        history = [r for r in rows if r["budget_usd"] == "40000.00" and
                   (r["span"], r["cost"], r["strategy"]) == key]
        assert len(history) == int(record["months"])
        is_hold = key[2] == "Hold"
        if is_hold:
            assert all(r["open_positions"] == "3" for r in history[:-1])
            assert len({r["cash_usd"] for r in history[:-1]}) == 1
            assert history[-1]["open_positions"] == "0"
        else:
            assert all(r["open_positions"] == "0" for r in history)
        m16 = history[15]
        assert m16["month"] == ("2021-04" if key[0] == "Long" else "2025-04")
        value = Decimal(40000) + sum(Decimal(r["change_usd"]) for r in history[:16])
        assert abs(value - Decimal(m16["liquidation_usd"])) < Decimal("1e-10")
        assert cents(value) == record["month16"]
        if key[2] in ("Fixed", "Hold"):
            checks.append(dict(span=key[0], cost=key[1], strategy=key[2], month=m16["month"],
                value_usd=cents(value), cash_usd=cents(Decimal(m16["cash_usd"])),
                open_positions=int(m16["open_positions"]),
                next_month_usd=cents(Decimal(history[16]["liquidation_usd"])),
                terminal_month=history[-1]["month"],
                terminal_cash_usd=cents(Decimal(history[-1]["cash_usd"]))))
        else:
            assert value < 104000
    assert len(checks) == 8
    assert sum(Decimal(row["value_usd"]) >= 104000 for row in checks) == 4
    assert sum(Decimal(row["cash_usd"]) >= 104000 for row in checks) == 2
    assert sum(record["market"] == "crypto" for record in ledger) == 18
    return checks


if __name__ == "__main__":
    output = (json.dumps(inspect(), indent=2) + "\n").encode("ascii")
    target = HERE / "Checkpoint.json"
    if target.exists():
        assert target.read_bytes() == output
    else:
        with target.open("xb") as file:
            file.write(output)
    print(output.decode("ascii"))
