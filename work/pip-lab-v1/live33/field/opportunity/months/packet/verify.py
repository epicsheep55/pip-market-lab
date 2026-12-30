"""Exact anonymous weighting of the sealed cycle packet. Python 3.12 -B -I -S."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
LIVE = HERE.parents[3]
BASE = runpy.run_path(str(HERE.parent / "verify.py"))
drift, count, require, overlap = (BASE[k] for k in ("drift", "count", "require", "overlap"))
SEAL = "3c6a3510d3ab42cde4643d9d226ddd4965dc8eac1fee4377a2b398e6d7b4e55f"


def packet():
    raw = (LIVE / "field/dataset/Receipt.json").read_bytes()
    require(sha256(raw).hexdigest() == SEAL, "packet changed")
    receipt = json.loads(raw)
    cycles = list(range(17738, 17750))
    require(receipt["cycles"] == cycles and receipt["before"] == cycles[0]-1 and
            receipt["sequence"]["complete_sequence"] and receipt["aggregate_complete"]
            and receipt["scope"] == "final" and not receipt["discrepancies"], "packet scope")

    def read(name):
        data = (LIVE / "operator" / name).read_bytes()
        require(sha256(data).hexdigest() == receipt["files"][name], "source changed")
        return json.loads(data)

    first = read("First.json")
    rows = [read(f"screens/{i}.json") for i in cycles]
    require([s["cycle"] for s in rows] == cycles and first["cycle"] == cycles[0]
            and first["published"] == rows[0]["at"], "cycle mismatch")
    require(all(a["at"] < b["at"] for a, b in zip(rows, rows[1:])), "chronology")
    return rows, receipt["totals"]


def verify():
    BASE["verify"]()  # prior example, identity of first observation and weighting controls
    rows, expected = packet()
    totals, labels, bases = Counter(), Counter(), Counter()
    reports, checks, per_report, pairs, per_check = [], [], [], [], []
    missing, report_intersection, label_intersection = [], [0, 0], [0, 0]
    for row in rows:
        c = row["counts"]
        n = count(c["candidates"], 3)
        r = count(c["reports"], n)
        q = count(c["requested"], n)
        p = count(c["complete"], q)
        f, s = count(row["failed"], q), count(row["skipped"], n)
        omissions = count(c["omissions"], n)
        require(q+s == n and f+p == q and r+omissions == n, "nonpartition")
        require(sum(count(k, n) for k in row["label_totals"].values()) == n, "label total")
        refused = row["label_totals"].get("entry_split_refused", 0)
        require(refused == f, "failure and refusal margins diverge")
        for k in ("candidates", "reports", "omissions", "requested", "complete"):
            totals[k] += c[k]
        totals.update(failed=f, skipped=s)
        for k in ("matched", "unmatched", "ballots", "approved", "entered", "reference"):
            totals[k] += count(row["row_counts"].get(k, 0))
        labels.update(row["label_totals"])
        bases[n] += 1
        if omissions:
            missing.append(row["cycle"])
        a = overlap(q, r, n)
        b = overlap(f, refused, n)
        require(a[0] == a[1], "checked/report intersection is not identified")
        for i in (0, 1):
            report_intersection[i] += a[i]
            label_intersection[i] += b[i]
        reports.append((n, r))
        checks.append((n, q))
        per_report.append((r, a[0]))
        pairs.append((n, p))
        per_check.append((q, p))

    require(dict(totals) == expected, "aggregate mismatch")
    require(bases == {1: 2, 2: 1, 3: 9} and missing == [17743], "coverage mismatch")
    require(report_intersection == [9, 9] and label_intersection == [2, 9], "bounds")
    require(labels == {"safety": 21, "recency": 1, "entry_split_refused": 9}, "failure margins")
    result = {k: drift(v) for k, v in dict(reports=reports, checks=checks, checked_reported=per_report,
                                         pairs=pairs, completed_checks=per_check).items()}
    targets = {
        "reports": (F(30,31), F(35,36), F(15,124)),
        "checks": (F(9,31), F(1,4), F(15,124)),
        "checked_reported": (F(3,10), F(1,4), F(2,15)),
        "pairs": (0, 0, F(15,124)),
        "completed_checks": (0, 0, F(10,63)),
    }
    for key, target in targets.items():
        x = result[key]
        require((x["pooled"], x["equal"], x["tv"]) == target, key)
    require(result["completed_checks"]["empty"] == 5, "zero-check cycles")
    require(result["reports"]["gap_bounds"] == [-F(5,1116)]*2 and
            result["checks"]["gap_bounds"] == [F(5,124)]*2, "gap signs")
    # Disproof by deliberate omission of an entire known cycle, kept outside the estimate.
    exclusion = [j for j, row in enumerate(rows) if row["cycle"] not in missing]
    require(drift([reports[j] for j in exclusion])["pooled"] == 1 and
            drift([checks[j] for j in exclusion])["pooled"] == F(9,28), "exclusion control")
    # Information exposure only. No successful routes are imputed.
    affected = sum(q > 0 for _, q in checks)
    affected_rows = sum(n for n, q in checks if q)
    require((affected, affected_rows, totals["failed"]) == (7, 21, 9), "failure concentration")
    result["scope"] = dict(omissions=totals["omissions"], affected_cycles=affected,
                           candidates_in_checked_cycles=affected_rows, failures=totals["failed"],
                           failure_label_margin_overlap=label_intersection,
                           checked_report_overlap=report_intersection)
    return result


if __name__ == "__main__":
    print(json.dumps(verify(), default=str, sort_keys=True))
