"""Read-only verification of authentic ledgers and in-memory tampering cases."""
from collections import Counter
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import runpy
from unittest.mock import Mock


m = runpy.run_path(str(Path(__file__).with_name("module.py")))


def reject(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError("invalid evidence was accepted")


def run():
    cases = m["load"]()
    assert len(cases) == 24 and sum(len(c["sales"]) for c in cases.values()) == 1624
    for case in cases.values():
        assert len({s["entry"] for s in case["sales"]}) == len(case["sales"])
        assert D(case["cash"]) == 8 + sum(D(s["credit"]) - D(s["debit"]) for s in case["sales"])
    # Synthetic single-sale ledger on an otherwise blank restart calendar.
    key = "24", "restart", "kucoin", "0"
    start = m["START"]["restart"]
    reviews = [dict(decision=m["stamp"](start + n*6*m["HOUR"]), symbol="", status="blank")
               for n in range(488)]
    reviews[0].update(symbol="ETH", status="bought")
    sale = dict(entry="2026-08-01T01:00Z", decision="2026-08-01T00:00Z", exit="2026-08-02T01:00Z",
                symbol="ETH", reason="time", debit=".5", credit=".51", net=".01", gross=".02",
                cap=".62", settled="8.01")
    shared = dict(sales="1", stops="0", gross=".02", cost=".01", cash="8.01",
                  no_best="8", no_asset="8", no_zec="8.01", top="ETH", passive="8")
    account = dict(shared, missing="0", unresolved="0", outstanding_debit="0", problem="",
                   positive="1", refused_close="0", refused_open="0", remaining_cash="8.01",
                   drawdown="0", control="8")
    summary = dict(shared, strategy="PIP-388", debit=".5", debit_over_start=".0625", net=".01",
                   fixed="0", other_cost=".01", best=".01", top_net=".01", zec_count="0",
                   zec_net="0", month_net=".01", no_month="8", empty_months="3", best_month="2026-08",
                   hours_low="24", hours_high="24", daily="8", passed="1")
    comparison = dict(days=122, selected=1, counts=dict(Counter(r["status"] for r in reviews)))

    def check(rows, rv=reviews, acc=account, duration=summary, evidence=comparison):
        return m["reconcile"](key, rows, rv, acc, duration, evidence, {})

    assert check([sale])["cash"] == "8.01"
    reject(check, [])
    reject(check, [sale, sale])
    reject(check, [dict(sale, settled="8")])
    reject(check, [dict(sale, exit="2026-08-02T00:00Z")])
    reject(check, [sale], reviews[:-1])
    reject(check, [sale], reviews, dict(account, outstanding_debit=".5"))
    reject(check, [sale], reviews, account, dict(summary, cash="9"))
    reject(check, [sale], reviews, account, summary, dict(comparison, counts={"blank": 488}))
    modified = Mock()
    modified.read_bytes.return_value = b"altered release"
    reject(m["pinned"], modified, sha256(b"original release").hexdigest())
    print("24 histories, 1,624 sale records and nine synthetic mismatches verified")


if __name__ == "__main__":
    run()
