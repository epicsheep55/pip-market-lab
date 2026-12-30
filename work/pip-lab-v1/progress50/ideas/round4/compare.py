"""Match the independent weekly-rule month and account aggregates."""
import csv
from decimal import Decimal as D
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
OTHER = HERE.parent / "critic" / "round4"


def keys(path, fields):
    with path.open(encoding="ascii", newline="") as f:
        rows = list(csv.DictReader(f))
    data = {tuple(r[k] for k in fields): r for r in rows}
    assert len(data) == len(rows)
    return data


def match():
    group = ("period", "micro")
    clock = group + ("month",)
    months = keys(HERE / "Monthly.csv", clock)
    independent = keys(OTHER / "Months.csv", clock)
    assert months.keys() == independent.keys() and len(months) == 60
    for key, row in months.items():
        for field in ("days", "full", "sales", "gross", "net", "cost"):
            assert D(row[field]) == D(independent[key][field]), (key, field)
    totals = keys(HERE / "Summary.csv", group)
    checked = keys(OTHER / "Totals.csv", group)
    assert totals.keys() == checked.keys() and len(totals) == 4
    fields = {"total_gross": "gross", "total_net": "net", "total_cost": "cost",
              "balance": "final", "balance_without_best": "without_best",
              "sales": "sales", "best_net": "best_net", "worst_net": "worst_net",
              "partial_months": "partial", "full_months": "full"}
    for prefix in ("full_", "partial_"):
        fields.update({prefix + "gain": prefix + "winning", prefix + "loss": prefix + "losing",
                       prefix + "inactive": prefix + "inactive"})
    for key, row in totals.items():
        other = checked[key]
        for name, ref in fields.items():
            assert D(row[name]) == D(other[ref]), (key, name)
        assert row["best"] == other["best"] and row["worst"] == other["worst"]
        assert row["gross_positive_net_loss"] == other["gross_positive_net_negative"]
        assert D(row["gross_without_best"]) == sum(
            D(rec["gross"]) for (p, m, month), rec in independent.items()
            if (p, m) == key and month != other["best"])
        assert D(row["balance_without_best"]) == D(8) + sum(
            D(rec["net"]) for (p, m, month), rec in independent.items()
            if (p, m) == key and month != other["best"])
    for scope in ("all", "early"):
        assert {month for (p, m, month), r in months.items()
                if (p, m, r["status"]) == (scope, "0", "loss")} == {
                    month for (p, m, month), r in months.items()
                    if (p, m, r["status"]) == (scope, "200", "loss")}
    print("60 months and four account summaries matched, including both best-month exclusions")
    for path in (HERE / "Review.md", OTHER / "Note.md"):
        links = re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8"))
        assert links and all((path.parent / link).exists() for link in links)
        print(path.name, len(links), "links checked")


if __name__ == "__main__":
    assert __debug__
    match()
