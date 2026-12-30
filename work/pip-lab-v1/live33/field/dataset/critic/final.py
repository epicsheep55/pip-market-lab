"""Anonymous, read-only reconstruction of attainable ballot totals."""
from collections import Counter
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
prior = runpy.run_path(str(HERE / "check.py"))
need = prior["need"]
PIN = "0f90a7c715718a6b74e7d71fe4a171ef287d6c76d54df65edea75eb1f7e9c4ca"


def possibilities(r):
    n, maximum = r["matched"], r["maximum_yes"]
    choices = [combinations(range(n), r[name]) for name in prior["ROLES"]]
    for migration, rug, macro in product(*choices):
        minimum = [sum(i in group for group in (migration, rug, macro)) for i in range(n)]
        # There are nine unreported roles. Their exact identities are immaterial
        # to a bound on affirmative vote counts.
        for yes in product(*(range(k, min(maximum, k + 9) + 1) for k in minimum)):
            if max(yes) != maximum:
                continue
            shared = set(migration) & set(rug)
            yield (sum(yes), len(shared), sum(x == 4 for x in yes),
                   sum(yes[i] == 4 for i in shared), len(set(rug) & set(macro)))


def check():
    prior["first"]()
    raw = [(prior["BASE"] / "screens" / f"{i}.json").read_bytes() for i in range(17738, 17750)]
    need(sha256(b"".join(sha256(x).digest() for x in raw)).hexdigest() == PIN, "screen drift")
    totals, minima, maxima = Counter(), [], []
    for cycle, block in enumerate(raw, 17738):
        screen = json.loads(block)
        need(screen["cycle"] == cycle, "wrong cycle")
        result = prior["check"](screen)
        need(result["reported_matches"] == result["candidates"] == result["reference"] and
             result["ballot_total_agrees"] and screen["counts"]["holds"] == 0, "incomplete")
        r = Counter(screen["row_counts"])
        need(r["MACRO_CHIEF"] == r["approved"] == r["entered"] ==
             r["risk_yes"] == r["preliminary"] == 0, "unexpected affirmative outcome")
        totals.update(r)
        models = list(possibilities(r))
        need(bool(models), "unattainable marginals")
        minima.append(tuple(map(min, zip(*models))))
        maxima.append(tuple(map(max, zip(*models))))
    lo, hi = (tuple(map(sum, zip(*bounds))) for bounds in (minima, maxima))
    need(lo == (43, 6, 1, 0, 0) and hi == (68, 9, 3, 1, 0), "attainable limits")
    keys = ("reference", "matched", "ballots", *prior["ROLES"])
    need(tuple(totals[k] for k in keys) == (31, 31, 372, 28, 9, 0), "totals")
    report = (HERE / "Report.md").read_bytes()
    need(sha256(report).hexdigest() == REPORT_PIN, "report changed")
    return dict(screens=len(raw), totals={k: totals[k] for k in keys},
                attainable={k: [a, b] for k, a, b in zip(
                    ("affirmative", "migration_and_rug", "four_votes", "four_with_both", "both_risks"),
                    lo, hi, strict=True)}, fresh_sales=0)


REPORT_PIN = "8538b40406ff5ea90d1fa1356349a4ddd035cbdfaa67b7df756c0b70929807f8"
if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
