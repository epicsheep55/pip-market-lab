"""PIP-571. Challenge the meaning of reviewed using only the existing fictional fixtures."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json
import sys

if sys.version_info[:2] != (3, 12) or not (sys.flags.isolated and sys.flags.no_site
                                         and sys.dont_write_bytecode and __debug__):
    raise SystemExit("Run Python 3.12 with -B -I -S")

base = Path(__file__).resolve().parents[3] / "desks33" / "follow"
fixture = run_path(str(base / "critic" / "check.py"))
api = run_path(str(base / "follow.py"))
sample, packet = fixture["sample"], fixture["packet"]
join, plus = api["_follow_windows"], fixture["plus"]
il_end, us_end = fixture["IL_END"], fixture["US_END"]
il_expiry, us_expiry = "2027-01-04T15:30:00Z", "2027-01-05T21:00:00Z"
il_at, us_at = plus(il_end, 5), plus(us_end, 5)
assert (datetime.fromisoformat(us_end) - datetime.fromisoformat(il_expiry)).total_seconds() == 19800


def replay(*rows, israel=None, cutoff=us_at):
    out = join(us=(*packet(*rows), us_at) if rows else None, il=israel,
               cutoff=cutoff, synthetic=True)
    assert out["synthetic"] and not out["independently_verified"]
    assert not out["live_authority"] and out["orders"] == 0
    assert out["summary"]["risk_hold"] == 4 and out["summary"]["archive"] == 6
    assert out["summary"]["gap"] + out["summary"]["observed"] == 10
    return out


def reason(out, country, symbol):
    row, = [r for r in out["observations"] if (r["country"], r["symbol"]) == (country, symbol)]
    assert row["pair"] is None
    return row["reason"]


# The same two false identities are each internally consistent on both dates.
a, b = sample("AAPL", "US", 1), sample("TSEM", "US", 2)
il = sample("TSEM", "IL", 3)
assert a[1]["issue_id"] != b[1]["issue_id"]


def assign(pair, other):
    code = other[1]["issue_id"]
    return pair[0], pair[1] | dict(issue_id=code, prior_issue_id=code)


swapped = assign(a, b), assign(b, a)
clean = replay(a, b)
assert clean["status"] == "reviewed" and clean["summary"]["observed"] == 2
assert clean["batches"]["IL"]["status"] == "missing"
assert reason(clean, "IL", "TSEM") == "fixed_window_missed"
assert packet(a, b)[1] != packet(*swapped)[1] and clean == replay(*swapped)
assert replay(a, assign(b, a))["status"] == "rejected"
assert replay(a, assign(b, il))["status"] == "rejected"
excluded = replay(sample("LGHL", "US", 4), sample("ABAT", "US", 5))
assert excluded["status"] == "reviewed" and excluded["summary"]["observed"] == 0

# When a rejected packet masks the expired window, preserve both facts.
no_roster = (packet(il)[0], None, il_at)
mixed = replay(a, b, israel=no_roster)
assert mixed["status"] == "partial" and mixed["summary"]["observed"] == 2
assert reason(mixed, "IL", "TSEM") == "batch_rejected"
assert reason(replay(a, b, cutoff=us_expiry), "US", "AMZN") == "fixed_window_missed"

for country, start, expiry, size in (("IL", il_end, il_expiry, 3), ("US", us_end, us_expiry, 7)):
    for stamp, expected in ((start, "not_yet_available"), (plus(start, 0.000001), "missing_pair"),
                            (plus(expiry, -0.000001), "missing_pair"), (expiry, "fixed_window_missed")):
        report = api["follow_windows"](cutoff=stamp)
        counts = Counter(r["reason"] for r in report["observations"]
                         if r["country"] == country and r["state"] == "gap")
        assert counts == {expected: size} and report["summary"]["observed"] == 0

print(json.dumps(dict(follow_sha256=sha256((base / "follow.py").read_bytes()).hexdigest(),
                      same_report_after_issue_swap=True, reviewed_excluded_only=excluded["summary"],
                      missing_roster=mixed["status"], boundary_cases=8, real_observations=0)))
