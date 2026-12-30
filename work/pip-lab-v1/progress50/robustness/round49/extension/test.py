from collections import Counter
import json
from pathlib import Path
import runpy


m = runpy.run_path(str(Path(__file__).with_name("module.py")))
start, hour = m["START"], m["HOUR"]
end = start + 5 * 24 * hour
audit, stamp = m["audit"], m["stamp"]


def run():
    rows = [dict(decision=stamp(start + 6 * i * hour), symbol="", status="blank") for i in range(20)]
    for i, status in ((4, "open"), (5, "close"), (11, "bought"), (12, "busy"), (16, "late")):
        rows[i].update(symbol="SOL", status=status)
    sale = dict(decision=rows[11]["decision"], symbol="SOL", entry=stamp(start + 67 * hour),
                exit=rows[12]["decision"], reason="stop")
    days = audit(rows, [sale], start, end)
    report = m["summarize"](days)
    assert report["unreviewed_days"] == 0 and report["blank_days"] == 1
    assert report["unfunded_days"] == 4 and report["nominated_unfunded_days"] == 3
    assert report["bought_reviews"] == report["busy_reviews"] == report["open_reviews"] == 1
    assert report["late_reviews"] == report["close_reviews"] == 1
    invalid = [(rows[4:], [sale]), (rows[1:], [sale]), (rows, []), (rows, [sale, sale]),
               (rows, [dict(sale, symbol="ETH")]), (rows, [dict(sale, entry=sale["exit"])])]
    for i, field, value in ((12, "status", "bought"), (2, "status", "missing"),
                            (5, "decision", rows[4]["decision"]), (16, "status", "close")):
        changed = rows.copy()
        changed[i] = dict(rows[i], **{field: value})
        invalid.append((changed, [sale]))
    for reviews, sales in invalid:
        try:
            audit(reviews, sales, start, end)
        except ValueError:
            continue
        raise AssertionError("incomplete evidence accepted")
    months = m["windows"]([Counter(blank=4) for _ in range(487)])
    assert len(months) == 13 and months["2026-08"]["days"] == 122
    assert all(row["days"] == row["blank_days"] == row["unfunded_days"] for row in months.values())
    print(len(invalid), "invalid inputs rejected, 13 synthetic windows reconciled")
    _, sales = m["archived"]()
    result = m["analyze"](sales)
    json.dumps(result, allow_nan=False)
    assert sum(len(w) for w in result.values()) == 52
    for (feed, micro), ledger in sales.items():
        for month, summary in result[feed + "|" + micro].items():
            year, number = map(int, month.split("-"))
            index = year * 12 + number - 1 + 4
            limit = f"{index // 12:04d}-{index % 12 + 1:02d}"
            funded = {r["entry"][:10] for r in ledger if month <= r["entry"][:7] < limit}
            assert summary["unfunded_days"] == summary["days"] - len(funded)
    print("All 52 windows reconcile independently by UTC purchase date")


if __name__ == "__main__":
    run()
