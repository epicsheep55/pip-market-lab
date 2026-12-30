"""Read-only comparison of event-time, hourly and free-cash calculations."""
import csv
from decimal import Decimal as D
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent


def verify():
    if not __debug__:
        raise RuntimeError("Assertions required")
    main = run_path(str(HERE/"audit.py"))["calculate"]()
    assert json.loads(json.dumps(main,default=str)) == json.loads((HERE/"Result.json").read_bytes())
    checks = run_path(str(HERE/"critic/check.py"))["check"]()
    assert checks == json.loads((HERE/"critic/Check.json").read_bytes())
    cash = run_path(str(HERE/"residual/check.py"))["check"]()
    with (HERE/"residual/FreeCash.csv").open(encoding="utf8",newline="") as file:
        assert cash == list(csv.DictReader(file))
    def key(s):
        return f"{s['window']}|{s['feed']}|{s['micro']}"
    assert len(checks) == len(main) == len(cash) == 8
    assert set(main) == set(map(key,checks)) == set(map(key,cash))
    for c in checks:
        m = main[key(c)]
        assert c["sales"] == m["sales"] and D(c["closing"]) == m["close"]
        assert D(c["peak"]) == m["peak"] and c["peak_at"] == m["peak_at"]
        assert c["max_sales"] == m["most_sales"]["sales"]
        assert c["max_enclosed"] == m["max_fully_enclosed"] == 1
        assert not any((c["hit_3"],c["hit_11"],m["gained_3_in_72h"],m["reached_11"]))
        for name in ("first","best"):
            x,y = c[name],m[name]
            assert x["sales"] == y["sales"] and x["enclosed"] == y["enclosed"]
            assert D(x["net"]) == y["net"]
            for side in ("start","end"):
                state = y[side]
                assert x[side] == state["time"]
                assert D(x["debit_"+side]) == state["open_debit"]
                assert D(x["r_"+side]) == state["realized_balance"]
                assert D(x["free_"+side]) == state["free_cash"]
    for row in cash:
        m = main[key(row)]
        assert D(row["peak_free"]) == m["peak"]
        assert D(row["first_debit"]) == m["first"]["end"]["open_debit"]
        assert D(row["first_free"]) == m["first"]["end"]["free_cash"]
        assert row["best_realized_start_utc"] == m["best"]["start"]["time"]
    assert sum(c["starts"] for c in checks) == 57896
    assert sum(c["sales"] for c in checks) == 420
    print("PASS 8 cases, 420 settlements, 57896 hourly starts matched, largest net",
          max(m["best"]["net"] for m in main.values()),"highest balance",
          max(m["peak"] for m in main.values()))


if __name__=="__main__":
    verify()
