import csv
import json
from decimal import Decimal as D
from fractions import Fraction as F
from pathlib import Path

from module import analyze


def synthetic(values, window="full"):
    key = (window, "kucoin", "0")
    rows = [dict(window=window, signal="kucoin", execution="kucoin", mode="daily", micro="0",
                 symbol=c, decision=str(i), net=v, debit="0.50", credit=str(D(".50") + D(v)))
            for i, (c, v) in enumerate(values)]
    return analyze({key: rows})["|".join(key)]


def samples():
    gain, flat, loss = ("BTC", ".02"), ("ETH", "0"), ("SOL", "-.01")
    result = synthetic([gain] * 101 + [loss])
    assert result["kept100"] == 101 and F(result["net100"]) == F("2.02")
    result = synthetic([gain] * 98 + [loss, flat, ("BTC", "-.20")])
    assert F(result["net100"]) == F("1.95") and result["kept100"] == 100
    result = synthetic([loss] * 100)
    assert D(result["net"]) == 0 and D(result["net100"]) == -1
    result = synthetic([gain] * 99 + [("ZEC", ".20")])
    assert D(result["net100"]) == D("2.18") and result["no_zec100"] is None
    assert result["no_zec_status100"] == "impossible"
    result = synthetic([gain] * 99)
    assert result["status100"] == "impossible" and result["net100"] is None
    result = synthetic([gain, loss], "restart")
    assert result["status100"] == "not_required" and result["net100"] is None
    print("6 synthetic checks passed")


def independently_check(rows, full, unconstrained, quota):
    # Keep or discard each sale in ledger order. State 100 includes every larger count.
    scale = 10 ** 12
    states = {0: 0}
    for row in rows:
        units = (F(row["credit"]) - F(row["debit"])) * scale
        assert units.denominator == 1
        updated = states.copy()
        for count, net in states.items():
            after = min(100, count + 1)
            candidate = net + units.numerator
            if after not in updated or candidate > updated[after]:
                updated[after] = candidate
        states = updated
    assert F(unconstrained) * scale == max(states.values())
    if full and 100 in states:
        assert F(quota) * scale == states[100]
    else:
        assert quota is None


def source_checks():
    root = Path(__file__).resolve().parents[3] / "source"
    def matched(name):
        with (root / name).open(encoding="utf-8", newline="") as stream:
            for r in csv.DictReader(stream):
                if r["mode"] == "daily" and r["signal"] == r["execution"]:
                    yield (r["window"], r["signal"], r["micro"]), r

    accounts = dict(matched("Accounts.csv"))
    assert len(accounts) == 8
    groups = {key: [] for key in accounts}
    for key, row in matched("Sales.csv"):
        groups[key].append(row)
    result = json.loads(json.dumps(analyze(groups)))
    for key, rows in groups.items():
        label = "|".join(key)
        data, account = result[label], accounts[key]
        assert account["missing"] == account["unresolved"] == "0"
        assert data["sales"] == int(account["sales"])
        assert F(data["recorded_net"]) + 8 == F(account["cash"])
        independently_check(rows, key[0] == "full", data["net"], data["net100"])
        independently_check([r for r in rows if r["symbol"] != "ZEC"], key[0] == "full",
                            data["no_zec"], data["no_zec100"])
        print(label, data)


if __name__ == "__main__":
    samples()
    source_checks()
