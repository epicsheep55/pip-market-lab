"""PIP-409. Use the pinned PIP-395 accounting routines on matched D+1 records only."""
import csv
from hashlib import sha256
from itertools import product
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
release = here.parent
prior = release.parent / "round49/residual"
PLAN = "9c33f3bc9fef619382e87f357d2680b1bb15c9903b21d95e933fe5a1fd14ab52"
assert sha256((prior / "attribute49.py").read_bytes()).hexdigest() == (
    "9ff36be6be35d5d3544705373fb8daf6768f5a237937f3c92bef43ba8f4f72e0")
sys.path.insert(0, str(prior))
import attribute49 as fixed


def tables(daily, previous, current):
    output = fixed.tables(daily, current, False) | fixed.tables(previous, current, True)
    repeated = [fixed.OVERLAP]
    for name, dataset in (("daily", daily), ("PIP-388", previous), ("PIP-409", current)):
        for feed, fee in product(("kucoin", "binance"), ("0", "200")):
            full = dataset[1]["full", feed, fee]
            restart = dataset[1]["restart", feed, fee]
            repeated.append([name, feed, fee, *fixed.overlap(full, restart, "2026-08-01T00:00Z")])
    output["Repeated.csv"] = repeated
    assert len(output) == 9 and all(len(r) == len(t[0]) for t in output.values() for r in t)
    return output


def report(pin):
    fixed.fixed.checked(release / "Plan.md", PLAN)
    current = fixed.load(release, pin)
    daily = fixed.load(release.parents[1] / "source")
    prior_r47 = fixed.load(release.parent / "round47", fixed.R47)
    output = tables(daily, prior_r47, current)
    assert not any((here / name).exists() for name in output)
    for name, rows in output.items():
        path = here / name
        with path.open("x", encoding="ascii", newline="") as f:
            csv.writer(f, lineterminator="\n").writerows(rows)
        print(name, len(rows)-1, sha256(path.read_bytes()).hexdigest())


if __name__ == "__main__":
    assert len(sys.argv) == 3 and sys.argv[1] == "--release"
    report(sys.argv[2])
