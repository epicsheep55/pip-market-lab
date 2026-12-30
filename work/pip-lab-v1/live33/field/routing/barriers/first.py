"""Reconcile sanitized skip counts only. No app, stage or live data access."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[3]
RECEIPTS = ROOT / "operator"
FIRST_PIN = "ddadc7a00c9ef18e0d740e39df65edb66e0fbe8c4379618350a5c83c3b137517"
SCREEN_PIN = "060a7ec875e2b32fa64526a41b89e37f5e7745093a59bd8d93d0aee35cc1b57d"
CLASS_PIN = "bfa8c688bc781869899a053ff5a830123b7a8d13e5554c9b452a98dc61801e36"


def require(ok, why):
    if not ok:
        raise AssertionError(why)


def read(path, pin):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == pin, f"Changed {path.name}")
    return data


def pre_reader():
    path = ROOT / "route_class/classify.py"
    read(path, CLASS_PIN)
    frozen = run_path(str(path))
    names = {frozen["classify"](s) for s in frozen["_FIXED"]
             if s.startswith(("Quote skipped ", "Quote deferred "))}
    require(names == {"safety", "recency", "account", "chart", "deferral", "setup", "no_reader"},
            "Changed classes")
    return names


def check_packet(screens):
    """Consume supplied rows only. Never infer a reason from a veto or an outage."""
    require(type(screens) is list and screens, "No screen receipts")
    pre = pre_reader()
    seen, reasons, totals = set(), Counter(), Counter()
    for row in screens:
        cycle, c, labels = row["cycle"], row["counts"], row["label_totals"]
        require(type(cycle) is int and cycle not in seen, "Invalid or duplicate cycle")
        seen.add(cycle)
        n, skipped, requested, failed, complete = (
            c["candidates"], row["skipped"], c["requested"], row["failed"], c["complete"])
        require(type(labels) is dict and all(type(k) is str for k in labels), "Invalid label totals")
        require(all(type(v) is int and v >= 0 for v in
                    (n, skipped, requested, failed, complete, *labels.values())), "Invalid count")
        require(n == skipped + requested == sum(labels.values()), "Candidate mismatch")
        require(requested == failed + complete, "Checked pair mismatch")
        counts = Counter({k: v for k, v in labels.items() if k in pre})
        require(sum(counts.values()) == skipped, "Pre-reader classes disagree with skips")
        reasons.update(counts)
        totals.update(candidates=n, skipped=skipped, requested=requested, failed=failed,
                      complete=complete, all_skipped=int(n > 0 and skipped == n),
                      empty=int(n == 0))
    return dict(cycles=len(seen), **totals, reasons=dict(reasons))


def check():
    first = json.loads(read(RECEIPTS / "First.json", FIRST_PIN))
    screen = json.loads(read(RECEIPTS / "screens/17738.json", SCREEN_PIN))
    require(first["cycle"] == screen["cycle"] == 17738 and first["published"] == screen["at"],
            "First and screen publication mismatch")
    # Observation time can differ even when the published scan is the same.
    def fixed_counts(row):
        return {k: v for k, v in row["counts"].items() if k != "now_ms"}
    require(fixed_counts(first) == fixed_counts(screen) and
            all(first[k] == screen[k] for k in ("skipped", "failed")), "First totals mismatch")
    require("label_totals" not in first and "quote_status" not in first, "Unexpected first labels")
    summary = check_packet([screen])
    require(summary["reasons"] == {"safety": 3} and summary["requested"] == 0
            and screen["gate"] == "no_checks" and screen["price_marks"] is True
            and screen["quote_health"] is False, "First-cycle evidence changed")
    return dict(cycle=17738, labels_in_first=0, **summary)
