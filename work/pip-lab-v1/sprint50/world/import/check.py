"""PIP-571. Check the limits of the aggregate handoff using only marked fixtures."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import sys


LAB = Path(__file__).resolve().parents[3]
FOLLOW = LAB / "desks33/follow"


def pinned(name, digest):
    path = FOLLOW / name
    assert sha256(path.read_bytes()).hexdigest() == digest
    return run_path(str(path))


def check():
    if (sys.version_info[:2] != (3, 12) or not __debug__ or not sys.flags.isolated
            or not sys.flags.no_site or not sys.dont_write_bytecode or len(sys.argv) != 1):
        raise SystemExit("Run standalone with Python 3.12 -B -I -S without arguments")
    api = pinned("follow.py", "dfe3cdfffc0abccb4492166fe0b5d3d6148e2972d7d566b52a35016420e1db13")
    build = pinned("verify.py", "4a5b5ef330432c77513b2b20d6f3e40066fc24269ab41827ab4304fd9f53c182")["artificial"]
    counts = pinned("inspect_local.py", "ec60fb533c68443f11495ba41503cfa3401a38f3d56356bcec2868dfad21a178")["_counts"]
    initial = api["follow"]()
    reader = api["_snapshot"]()[2]
    for name, field, size in (("close_pair/header.csv", "HEADER", 18),
                              ("year_turn/roster_header.csv", "ROSTER", 21)):
        header = (LAB / "world33" / name).read_text(encoding="ascii").splitlines()
        assert header == [reader[field]] and len(header[0].split(",")) == size

    examples = {}
    for country, total in (("IL", 3), ("US", 7)):
        window = initial["windows"][country]
        candidates = [r for r in initial["observations"] if r["country"] == country and r["state"] == "gap"]
        assert len(candidates) == total
        summary = None
        for row in candidates:
            packet = build(country, [row], window)
            examples.setdefault(country.lower(), packet)
            result = api["_follow"](*packet, synthetic=True)
            assert result["status"] == "reviewed" and result["synthetic"]
            seen = [r for r in result["observations"] if r["state"] == "observed"]
            assert len(seen) == 1 and seen[0] == row | dict(state="observed", reason=None, pair=seen[0]["pair"])
            assert seen[0]["pair"]["evidence"] == "synthetic"
            assert api["follow"](*packet)["status"] == "rejected"
            # A different listing at the same cutoff produces the very same CLI summary.
            if summary is None:
                summary = counts(result)
                assert set(summary) == {"status", "summary", "cutoff", "windows", "orders",
                                        "independently_verified", "research_only"}
                assert summary["summary"] == dict(denominator=20, observed=1, gap=9, risk_hold=4, archive=6)
                assert set(summary["windows"]) == {"US", "IL"}
                assert all(set(w) == {"prior", "close", "after", "before"} for w in summary["windows"].values())
            assert counts(result) == summary and summary["summary"]["observed"] == 1

    expiry = initial["windows"]["US"]["expires_utc"]
    replay = api["_follow_windows"](**examples, cutoff=expiry, synthetic=True)
    assert replay["summary"] == dict(denominator=20, observed=2, gap=8, risk_hold=4, archive=6)
    assert not replay["orders"] and not replay["live_authority"] and not replay["independently_verified"]
    missed = Counter()
    for row in replay["observations"]:
        if row["state"] == "observed":
            assert row["pair"]["batch_cutoff_utc"] == examples[row["country"].lower()][2]
        else:
            assert row["pair"] is None
            if row["state"] == "gap":
                assert row["reason"] == "fixed_window_missed"
                missed[row["country"]] += 1
    assert missed == {"IL": 2, "US": 6}
    assert api["follow"]() == initial and initial["summary"]["observed"] == 0
    print("Synthetic only | headers 18/21 | identical summaries IL 3/3, US 7/7 | public refusals 10/10")
    print("Sparse synthetic replay | retained 2 | missed IL 2, US 6 | held 4 | archived 6 | actual pairs 0")


if __name__ == "__main__":
    check()
