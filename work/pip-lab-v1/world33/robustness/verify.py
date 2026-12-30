"""Verify locally with Python 3.12 -B -I -S. Reads only project study files."""
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]


def receipt(base, filename):
    data = json.loads((HERE / filename).read_bytes())
    for rel, pin in data.items():
        path = (base / rel.replace(chr(92), "/")).resolve()
        assert path.is_relative_to(base)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == pin, rel
    return len(data)


def check_claims():
    with (HERE / "Windows.csv").open(encoding="utf-8", newline="") as f:
        table = {(r["cost"], r["start"], r["width"]):r for r in csv.DictReader(f)}
    summary = json.loads((HERE / "Result.json").read_bytes())
    assert len(table) == 920
    for cost, values in summary.items():
        days = sorted(t for c,t,w in table if c == cost and w == "all")
        jan = [t for t in days if t.endswith("-01")]
        assert len(days) == 115 and len(jan) == 10
        for era, selection in (("january", jan), ("early", jan[:5]), ("late", jan[5:]), ("rolling", days)):
            stats = values[era]
            def avg(seq):
                numbers = list(seq)
                return sum(numbers) / len(numbers)
            for tag, figures in stats["widths"].items():
                for label, val in figures.items():
                    actual = avg(Decimal(table[cost,t,tag][label]) for t in selection)
                    assert abs(actual-Decimal(val)) <= Decimal("1e-9")
            delta = {t:Decimal(table[cost,t,"all"]["cash"])-Decimal(table[cost,t,"8"]["cash"])
                     for t in selection}
            best = max(delta,key=delta.get)
            assert best == stats["best_edge_start"]
            assert abs(Decimal(stats["mean_edge"])-avg(delta.values())) < Decimal("2e-9")
            ablated = avg(v for t,v in delta.items() if t != best)
            assert abs(ablated - Decimal(stats["mean_edge_without_best"])) < Decimal("2e-9")
        full = [table[cost,t,"all"] for t in jan]
        assert [r["winner"] for r in full if Decimal(r["hit"])] == ["AMD","NVDA"]
        assert sum(Decimal(r["oracle_hit"]) for r in full) == 7
        non_hits = [Decimal(r["cash"])-Decimal(table[cost,r["start"],"8"]["cash"])
                    for r in full if not Decimal(r["hit"])]
        assert len(non_hits) == 8 and round(sum(non_hits)/8) == (-966 if cost=="standard" else -963)
        assert values["january"]["positive_edge"] == 6
        assert values["january"]["losses"] == 3
        assert values["january"]["omit"]["positive_edges"] == 128
        assert Decimal(values["late"]["mean_edge_without_best"]) < 0


def main():
    if not (__debug__ and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site):
        raise RuntimeError("use python -B -I -S")
    checked = receipt(LAB, "Freeze.json")
    sealed = receipt(HERE, "Pins.json")
    owners = json.loads((HERE / "Owners.json").read_bytes())
    assert [r["id"] for r in owners] == ["robustness", "peer_drop", "critic"]
    for r in owners:
        assert (HERE / r["file"]).is_file()
    for md in (HERE/"Review.md", HERE/"peer_drop/Audit.md", HERE/"critic/Note.md"):
        for ref in re.findall(r"\]\(([^)]+)\)", md.read_text(encoding="utf-8")):
            path = (md.parent / ref).resolve()
            assert path.is_relative_to(LAB) and path.is_file(), ref
    sys.path.insert(0, str(HERE))
    from peer_drop import audit, omissions
    from critic import check
    import compare
    cohort = audit.run()
    independent = check.run()
    omit = omissions.run()
    assert cohort["rows_per_cost"] == 14494 and cohort["january_rows_per_cost"] == 1259
    assert independent["numeric"] == 9200 and omit == 512
    for name, data in compare.artifacts().items():
        assert data.encode("utf-8") == (HERE/name).read_bytes(), name
    check_claims()
    print(json.dumps(dict(status="verified", frozen=checked, sealed=sealed, omission_means=omit,
                          rows_per_cost=cohort["rows_per_cost"], independent=independent), sort_keys=True))


if __name__ == "__main__":
    main()
