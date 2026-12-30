"""PIP-179. After collection, verify the archive and control arithmetic without altering the replay."""
import csv
import hashlib
import json
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "next_six"


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def load_json(file):
    return json.loads(file.read_bytes().decode("utf-8-sig"))


def load_csv(file):
    with file.open(newline="", encoding="utf-8-sig") as stream:
        return list(csv.DictReader(stream))


def utc(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat(timespec="milliseconds")


def main():
    entry = load_json(SOURCE / "Received.json")
    assert entry["open"] == load_json(SOURCE / "Started.json")
    receipt = load_json(HERE / "Receipt.json")
    sealed = load_json(HERE / "Freeze.json")
    assert sha(HERE / "Freeze.json") == "c8082391dd491ab4f12835d12fc7b6dec8fd61fd7c9e8119901bc9de920c8ec2"
    assert sha(SOURCE / "Plan.md") == sealed["plan"]
    assert all(sha(HERE / f) == h for f, h in (sealed["implementation"] | receipt["sha256"]).items())
    first = 1798488000000
    end = first + 141 * 60000 - 1
    assert entry["open"]["first"] == first and entry["open"]["last"] == end
    assert datetime.fromisoformat(sealed["frozen_utc"]) < datetime.fromtimestamp(first / 1000, timezone.utc)
    universe = "ADA ATOM BNB BTC DOGE ETC ETH LINK LTC TRX XLM XRP SOL".split()
    assert entry["open"]["names"] == [record["name"] for record in entry["records"]] == universe
    accepted, invalid = [], []
    previous = first + 146 * 60000
    for record in entry["records"]:
        s = record["name"]
        assert record["query"] == dict(symbol=s+"USDT", startTime=first, endTime=end, limit=141, interval="1m")
        (event,) = record["observed"]
        assert previous <= event["sent"] <= event["then"] < first + 175 * 60000
        assert event["count"] == 141 and event["condition"] == record["status"]
        previous = event["then"]
        file = SOURCE / "prices" / (s + ".csv")
        if record["status"] == "invalid":
            assert not file.exists() and s in receipt["validation_failures"]
            invalid.append(s)
            continue
        assert record["status"] == "accepted" and sha(file) == receipt["prices"][s]["sha256"]
        candles = load_csv(file)
        assert len(candles) == 141
        for i, row in enumerate(candles):
            assert int(row["open_ms"]) == first + i * 60000
            assert int(row["close_ms"]) == first + i * 60000 + 59999
            assert int(row["trades"]) > 0 and Decimal(row["volume"]) > 0
            o,h,l,c = (Decimal(row[k]) for k in ("open", "high", "low", "close"))
            assert 0 < l <= min(o,c) <= max(o,c) <= h
        accepted.append(s)
    sent = entry["records"][0]["observed"][0]["sent"]
    assert utc(sent).replace("+00:00","Z") == entry["open"]["opened"]
    assert previous / 1000 <= datetime.fromisoformat(receipt["offline_read_utc"]).timestamp()
    assert not receipt["file_clock_flags"]
    assert invalid == ["ATOM", "ETC", "XLM"] and "SOL" in accepted
    result = load_json(HERE / "Summary.json")
    assert result["missing_primary"] == invalid and not result["missing_SOL"]
    assert result["known_decision_count"] == 0 and result["unknown_decision_count"] == 6
    assert result["unknown_upper_bounds"] == 72 and not load_csv(HERE / "Bounds.csv")
    assert result["passes_two_cost_comparison"] is None
    sol = load_csv(SOURCE / "prices" / "SOL.csv")
    a = Decimal(sol[21]["open"]) * 100
    b = Decimal(sol[140]["open"]) * 100
    assert a == int(a) and b == int(b)
    stake = 620000
    gross = stake * int(b) // int(a)
    sales = load_csv(HERE / "Sales.csv")
    assert len(sales) == 3
    checks = {}
    for cost, per_side, fraction in (("standard",3100,998), ("stress",6200,995), ("low",310,999)):
        comp = result["comparisons"][cost]
        assert comp["status"] == "unknown" and all(v is None for k,v in comp.items() if k!="status")
        rules = result["reports"][cost]
        for rule in ("Separate", "Joint", "Fixed", "Hold"):
            assert rules[rule]["status"] == "unknown" and rules[rule]["missing"] == invalid
            assert all(rules[rule][k] is None for k in ("sales","ending_cash","net","unknown_exits"))
        assert rules["Cash"]["ending_cash"] == 8000000 and rules["Cash"]["sales"] == 0
        (sale,) = [s for s in sales if s["cost"] == cost]
        assert sale["name"] == sale["rule"] == "SOL" and sale["reason"] == "hold"
        assert sale["entry"] == "21" and sale["exit"] == "140"
        assert Decimal(sale["entry_price"]) * 100 == a and Decimal(sale["exit_price"]) * 100 == b
        debit = stake + per_side * 2
        credit = stake * int(b) * fraction**2 // (int(a) * 1000000)
        charge = gross - credit + 2 * per_side
        assert all(int(sale[k]) == v for k,v in dict(gross=gross, debit=debit, credit=credit,
                                                      net=credit-debit, costs=charge).items())
        assert rules["SOL"]["ending_cash"] == 8000000 + credit - debit
        assert rules["SOL"]["sales"] == rules["SOL"]["losses"] == 1
        checks[cost] = dict(debit=debit, credit=credit, total_charges=charge, net=credit-debit,
                            ending=8000000+credit-debit)
    proof = {
        "purpose": "Post-collection check of coverage and passive controls only",
        "interval_utc": [utc(first),utc(end)], "collection_utc": [utc(sent),utc(previous)],
        "records": len(universe), "one_attempt_per_name": True, "reported_rows_per_response":141,
        "verified_primary_names": accepted[:-1], "verified_primary_rows": (len(accepted)-1)*141,
        "unavailable_primary_names": invalid, "unavailable_reason_detail": "Provider rows unavailable for independent review",
        "verified_SOL_rows":141, "unknown_decisions":6, "unknown_upper_bounds":72,
        "cash_microdollars":8000000, "unique_SOL_path":1, "SOL_open_cents":[int(a),int(b)],
        "SOL_gross_proceeds_microdollars":gross, "SOL_cases_microdollars":checks,
        "sha256": {f:sha(SOURCE / f) for f in ("Started.json","Received.json","Plan.md")} |
                  {f:sha(HERE / f) for f in ("Receipt.json","audit_archive.py")}
    }
    (HERE / "Coverage.json").write_text(json.dumps(proof, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(proof, indent=2))


if __name__ == "__main__":
    main()
