"""Offline comparison against the lead's report code, after sealing the independent arithmetic."""
from collections import Counter
from datetime import datetime, timedelta, UTC
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import runpy
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
TEST = runpy.run_path(str(HERE / "test_offline.py"))
CHECK = TEST["CHECK"]  # Installs the offline-only audit hook before loading the lead's report.
LEAD = runpy.run_path(str(HERE.parent / "report.py"))
RULES = sys.modules["records"].rules()
NAMES, SLOTS = CHECK["NAMES"], CHECK["CLOCKS"]
clock, save, props = TEST["clock"], TEST["save"], TEST["props"]
require, decimal = CHECK["require"], TEST["decimal"]
SEED = 219029
AS_OF = clock("2030") + timedelta(minutes=5)
MARKER = "offline-fixture"


class FixtureClock(datetime):
    @classmethod
    def now(cls, tz=None):
        return AS_OF + timedelta(seconds=1)


def random_body(record, rng):
    """Vary depth, midpoint, price gaps and liquidity entirely from synthetic inputs."""
    name = record["asset"]
    rule = CHECK["RULES"][name]
    mid_ticks = (450000, 500000, 250000, 6000, 6000, 60000, 900000)[NAMES.index(name)]
    mid_ticks = rng.randint(mid_ticks // 2, mid_ticks * 3 // 2)
    for side, sign in (("asks", 1), ("bids", -1)):
        n = rng.choice([1, 2, 20, rng.randint(3, 19)])
        target = rng.choice((F("0.62"), F(3100), F(3100), F(3100)))
        lots = max(1, target // (rule.step * rule.tick * mid_ticks))
        levels = []
        ticks = mid_ticks + sign * rng.randint(1, 1 + mid_ticks // 600)
        for _ in range(n):
            qty = rule.step * max(1, rng.randint(1, 3 * lots) // n)
            levels.append([decimal(ticks * rule.tick), decimal(qty)])
            ticks += sign * rng.randint(1, 1 + mid_ticks // 3000)
        record["data"][side] = levels
    raw = json.dumps(dict(code="200000", data=record["data"]), separators=(",", ":"))
    record.update(raw=raw, bytes=len(raw), sha256=sha256(raw.encode("ascii")).hexdigest())


def simulated_slot(folder, token, prior, kind, rng):
    parent = folder / token
    parent.mkdir()
    begin = save(parent / "Begin.json", dict(slot=token, utc=clock(token).isoformat(),
                 public_clear=True, freeze=MARKER, previous=prior))
    names = NAMES[:3] if kind in ("partial", "stop", "interrupt") else NAMES
    hashes = {}
    for name in names:
        record = props(token, name)
        if kind == "random":
            random_body(record, rng)
        elif kind == "stale" and name == "ETH":
            record.update(state="excluded", reason="cache_age", age=16)
        elif kind == "stop" and name == names[-1]:
            for field in ("raw", "bytes", "sha256", "data"):
                del record[field]
            record.update(state="stopped", reason="access", status=403)
        hashes[name] = save(parent / (name + ".json"), record)
    if kind == "interrupt":
        return None
    state = {"stop": "stopped", "partial": "window_closed"}.get(kind, "complete")
    seal = clock(token) + timedelta(seconds=293 if kind == "partial" else 60)
    return save(parent / "End.json", dict(slot=token, begin=begin, status=state,
                utc=seal.isoformat(), files=hashes))


def fixture(scenario, rng):
    with TemporaryDirectory(dir=HERE, prefix="offline-fixture-") as tmp:
        root = Path(tmp).resolve()
        require(root.parent == HERE, "unexpected fixture directory")
        folder = root / "captures"
        folder.mkdir()
        prior = None
        for token, kind in zip(SLOTS, scenario):
            if kind == "absent":
                continue
            if kind == "blocked":
                save(folder / "VenueBlocked.json", dict(utc=clock(token).isoformat(),
                                                       freeze=MARKER, previous=prior))
                break
            prior = simulated_slot(folder, token, prior, kind, rng)
        value = LEAD["snapshot"](RULES, MARKER, AS_OF, folder)
        require(LEAD["finished"](value), "fixture did not reach closure")
        (root / "Final.json").write_bytes(LEAD["encode"](value))
        # This pre-freeze integration harness substitutes a local directory, date and
        # placeholder lock only. The actual checker has no command-line overrides.
        with patch.dict(CHECK["run"].__globals__, ROOT=root, datetime=FixtureClock,
                        verified_freeze=lambda: MARKER):
            receipt = CHECK["run"](False)
        LEAD["verify_review"](value, receipt)
        require(receipt["inventory_fields_compared"] > 0 and receipt["differences"] == 0,
                "incomplete comparison")
        return {k: receipt[k] for k in ("result_sha256", "expected_rows", "fully_priced",
                                       "unpriced", "fields_compared", "summary_fields_compared",
                                       "inventory_fields_compared", "operator_review_needed")}, value["rows"]


def main():
    scenarios = {
        "empty": (),
        "denied_before_first": ("blocked",),
        "denied_after_gap": ("full", "absent", "blocked"),
        "stopped": ("full", "stop"),
        "interrupted": ("full", "interrupt"),
        "missed_and_stale": ("stale", "absent", "full", "partial"),
        "complete": ("full",) * 6,
    }
    scenarios.update({"mixed_" + str(i): ("random",) * 6 for i in range(8)})
    reports, totals = {}, Counter()
    rng = Random(SEED)
    for label, scenario in scenarios.items():
        reports[label], rows = fixture(scenario, rng)
        totals.update(r["status"] for r in rows)
    evidence = {
        "scope": "Synthetic comparison only. Temporary local fixtures used a fixed date and test marker.",
        "python": sys.version.split()[0], "seed": SEED, "scenarios": reports,
        "counts": dict(totals), "rows": sum(totals.values()),
        "row_fields": sum(x["fields_compared"] for x in reports.values()),
        "summary_fields": sum(x["summary_fields_compared"] for x in reports.values()),
        "inventory_fields": sum(x["inventory_fields_compared"] for x in reports.values()),
        "differences": 0, "network_requests": 0, "orders": 0,
        "sha256": {filename: sha256((HERE / filename).read_bytes()).hexdigest()
                   for filename in ("../report.py", "../records.py", "../study.py", "reference.py",
                                    "check.py", "test_offline.py", "integration.py")},
    }
    if "--record" in sys.argv:
        CHECK["write_once"](HERE / "Integration.json", evidence)
    print(json.dumps({k: v for k, v in evidence.items() if k not in ("scenarios", "sha256")},
                     sort_keys=True))


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and not sys.flags.optimize, "Use Python 3.12 -B -I -S")
    require(sys.argv[1:] in ([], ["--record"]), "usage: integration.py [--record]")
    main()
