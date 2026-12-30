"""Additional check of this closed failure using local derived records only."""
from pathlib import Path
import json

HERE=Path(__file__).resolve().parent


def check():
    if not __debug__:
        raise RuntimeError("Requires assertions")
    record=json.loads((HERE/"Observation.json").read_bytes())["report"]
    rows={r["symbol"]:r for r in record["comparison"]["rows"]}
    assert len(rows)==18 and list(record["choices_once"])==["AAPL"]
    assert record["choices"]=={"all":"AAPL","tagged":"AAPL"}
    assert record["comparison"]["receipt_gap_ns"]==896165506100
    assert rows["AAPL"]["source_gap_ns"]==896175074291
    assert rows["AAPL"]["reasons"]==["receipt_gap_short","source_gap_short"]
    assert max(rows["AAPL"]["age_ns"])<1_400_000_000
    assert sum(r["matched"] for r in rows.values())==10
    assert sum(r["matched"] and max(r["age_ns"])<=30*10**9 for r in rows.values())==9
    enough=[r for r in rows.values() if r["source_gap_ns"]>=900*10**9]
    assert len(enough)==2 and all("first_old" in r["reasons"] for r in enough)
    repeats=[r for r in rows.values() if r["source_gap_ns"]==0]
    assert len(repeats)==3 and all("first_old" in r["reasons"] and "second_old" in r["reasons"] for r in repeats)
    fields=("price_change","midpoint_change","half_spreads","fees","entry_cost","proceeds","net",
            "stress_entry_cost","stress_proceeds","stress_net")
    for r in rows.values():
        assert r["status"]=="held" and "receipt_gap_short" in r["reasons"]
        assert all(r[field] is None for field in fields)
        assert all(b["affordable"] is None and b["stress_affordable"] is None
                   and not b["supported"] and not b["resilient"] for b in r["budgets"].values())
    return {"held":18,"unknown_dollar_fields":len(fields)*len(rows),"unknown_affordabilities":72}


if __name__=="__main__":
    print(json.dumps(check()))
