"""Synthetic records only. Check the three denominators and refusal attribution."""
from decimal import Decimal as D
from pathlib import Path
from runpy import run_path


lib = run_path(str(Path(__file__).with_name("concentration.py")))


def summary(counts):
    return lib["concentration"]({n: {"count": counts.get(n, 0)} for n in lib["NAMES"]}, "count")


if __name__ == "__main__":
    two = summary({"ETH": 2, "BTC": 2})
    three = summary({"ETH": 1, "BTC": 2, "SOL": 1})
    assert two["top"] == "BTC" and two["top_pct"] == three["top_pct"] == 50
    assert two["hhi"] == D(".5") and three["hhi"] == D(".375")
    assert summary({})["top_pct"] == summary({})["hhi"] == ""
    reviews = [dict(decision=d, symbol=s, status=t) for d, s, t in (
        ("2026-08-01T00:00Z", "ETH", "bought"),
        ("2026-08-01T06:00Z", "ETH", "busy"),
        ("2026-08-01T12:00Z", "BTC", "busy"),
        ("2026-08-01T18:00Z", "BTC", "close"),
        ("2026-08-02T00:00Z", "BTC", "open"),
        ("2026-08-02T06:00Z", "", "blank"),
        ("2026-08-02T12:00Z", "SOL", "bought"),
        ("2026-08-02T18:00Z", "BTC", "late"),
    )]
    sales = [
        dict(decision=reviews[0]["decision"], symbol="ETH", entry="2026-08-01T01:00Z",
             exit="2026-08-01T12:00Z", units="1", buy=".45", debit=".45065",
             credit=".44", net="-.01065", settled="7.98935"),
        dict(decision=reviews[6]["decision"], symbol="SOL", entry="2026-08-02T13:00Z",
             exit="2026-08-02T13:00Z", units="1", buy=".60", debit=".6008",
             credit=".62", net=".0192", settled="8.00855"),
    ]
    by_name, totals, layers, blocked, cash = lib["tally"](reviews, sales, 200)
    assert totals["nominations"] == 7 and totals["blank"] == totals["late"] == 1
    assert totals["busy"] == 2 and blocked["ETH", "ETH"] == blocked["BTC", "ETH"] == 1
    assert totals["failed_size_checks"] == 2 and by_name["BTC"]["close"] == by_name["BTC"]["open"] == 1
    assert [layers[k]["top"] for k in lib["LAYERS"]] == ["BTC", "ETH", "SOL"]
    assert by_name["SOL"]["debit_pct"] > by_name["SOL"]["bought_pct"] == 50
    assert totals["debit"] == D("1.05145") and cash == D("8.00855")
    for invalid in ([dict(sales[0], exit="2026-08-01T11:00Z"), sales[1]],
                    [dict(sales[0], debit=".45"), sales[1]], sales[:1], sales[::-1]):
        try:
            lib["tally"](reviews, invalid, 200)
        except ValueError:
            continue
        raise AssertionError("invalid synthetic lot passed")
    assert len(by_name) == 7 and by_name["BTC"]["bought"] == 0 and by_name["BTC"]["debit"] == 0
    assert by_name["BTC"]["nominations"] == 4 and by_name["BTC"]["busy_other"] == 1
    assert by_name["TAO"]["nominations"] == by_name["TAO"]["bought"] == by_name["TAO"]["debit"] == 0
    refused = [dict(reviews[0], symbol="SOL", status="open"), dict(reviews[1], status="close")]
    idle_coins, idle, ranks, _, balance = lib["tally"](refused, [], 0)
    assert len(idle_coins) == 7 and balance == 8 and idle["failed_size_checks"] == 2
    assert ranks["nominations"]["top"] == "ETH" and ranks["bought"]["top"] == ranks["debit"]["top"] == ""
    blanks = [dict(r, symbol="", status="blank") for r in reviews]
    unseen, counts, ranks, _, _ = lib["tally"](blanks, [], 200)
    assert counts["blank"] == 8 and counts["nominations"] == 0
    assert all(v["nominations"] == v["bought"] == v["debit"] == 0 for v in unseen.values())
    assert all(not layer["top"] and layer["top_pct"] == "" for layer in ranks.values())
    assert sum(v["bought"] for v in by_name.values()) == len(sales)
    assert totals["nominations"] == totals["busy"] + totals["late"] + totals["failed_size_checks"] + len(sales)
    cases = lib["compare_rows"](
        {(0,"AAA"):"bought", (1,"AAA"):"busy", (2,"BBB"):"bought", (3,"CCC"):"bought"},
        {(0,"AAA"):"bought", (1,"AAA"):"bought", (2,"BBB"):"busy", (3,"BBB"):"bought"})
    assert cases["same_pick"] == 3 and cases["both_funded"] == 1
    assert cases["new_only_former_busy"] == cases["old_only_now_busy"] == 1
    assert cases["funded_new_only_changed"] == cases["funded_old_only_changed"] == 1
    assert not any(lib["compare_rows"]({}, {}).values())
    print("23 synthetic checks and 4 invalid ledger cases passed")
