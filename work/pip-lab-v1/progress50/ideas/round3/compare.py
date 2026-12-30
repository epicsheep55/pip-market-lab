"""Use the independent interval counts to cross-check the attribution and shares."""
import csv
from fractions import Fraction as F
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
CRITIC = HERE.parent / "critic" / "round3"


def table(path):
    with path.open(encoding="ascii", newline="") as stream:
        return list(csv.DictReader(stream))


def match():
    other = table(CRITIC / "Counts.csv")
    results = table(HERE / "ByAsset.csv")
    stages = table(HERE / "Stages.csv")
    assert len(other) == len(results) == 42 and len(stages) == 6
    grouped = {}
    for first, second in zip(results, other, strict=True):
        assert all(first[key] == value for key, value in second.items())
        grouped.setdefault((second["period"], second["rule"]), []).append(second)
    totals = {key: 0 for key in ("reviews", "no_signal", "picks", "busy", "late",
                                 "sized", "failed", "bought")}
    for summary in stages:
        key = summary["period"], summary["rule"]
        rows = grouped.pop(key)
        assert len(rows) == len({r["symbol"] for r in rows}) == 7
        shares = {}
        for item in ("picks", "busy", "late", "sized", "failed", "bought", "debit"):
            total = sum(F(r[item]) for r in rows)
            assert total == F(summary[item])
            if item in ("picks", "sized", "bought", "debit"):
                shares[item] = {r["symbol"]: 100 * F(r[item])/total for r in rows}
                group = shares[item]
                assert sum(group.values()) == 100
                assert abs(sum(x*x for x in group.values()) - F(summary[item + "_hhi"])) <= F(1, 200)
                assert abs(max(group.values()) - F(summary[item + "_leader_pct"])) <= F(1, 20000)
                assert set(summary[item + "_leader"].split("/")) == {
                    k for k, x in group.items() if x == max(group.values())}
        for r in results:
            if (r["period"], r["rule"]) != key:
                continue
            weights = {stage: group[r["symbol"]] for stage, group in shares.items()}
            fractions = {name+"_share_pct": x for name, x in weights.items()}
            fractions.update(bought_per_pick_pct=100 * F(r["bought"]) / F(r["picks"]),
                             bought_per_sized_pct=100 * F(r["bought"]) / F(r["sized"]),
                             timing_change_pp=weights["sized"] - weights["picks"],
                             sizing_change_pp=weights["bought"] - weights["sized"])
            for col, x in fractions.items():
                assert abs(F(r[col]) - x) <= F(1, 20000), (key, col, r["symbol"])
        for name in totals:
            totals[name] += int(summary[name])
    assert not grouped
    print("42 matching rows, 294 counts or debits and 336 exact-ratio checks")
    print(totals)
    for note in (HERE / "Review.md", CRITIC / "Note.md"):
        links = re.findall(r"\]\(([^)]+)\)", note.read_text(encoding="utf-8"))
        assert links and all((note.parent / target).is_file() for target in links)
        print(note.parent.parent.name, len(links), "links")
    text = (HERE / "Review.md").read_text(encoding="utf-8")
    for summary in stages:
        label = "Full" if summary["period"] == "all" else "Earlier"
        label += " " + summary["rule"].split("/")[-1]
        subset = {r["symbol"]: r for r in other if r["rule"] == summary["rule"]
                  and r["period"] == summary["period"]}
        zec, tao = subset["ZEC"], subset["TAO"]
        vals = {k: 100 * F(zec[k]) / F(summary[k]) for k in ("picks", "sized", "bought", "debit")}
        zec_line = [label] + [f"{zec[k]}/{int(summary[k]):,} · {float(vals[k]):.2f}%"
                              for k in ("picks", "sized", "bought")]
        zec_line += [f"{float(vals['bought']-vals['sized']):+.2f}",
                     f"${float(zec['debit']):.2f} · {float(vals['debit']):.2f}%"]
        tao_line = [label] + [tao[k] for k in ("picks", "busy", "late", "sized", "bought")]
        for cells in (zec_line, tao_line):
            assert "| " + " | ".join(cells) + " |" in text, cells
    print("12 summary rows matched")


if __name__ == "__main__":
    assert __debug__
    match()
