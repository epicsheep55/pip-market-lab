"""Check each distributed local report, plus attempts to relabel the known invented example."""
import contextlib
import io
import json
import re
import sys
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
OUT = BASE / "reports"
sys.path.insert(0, str(HERE))
from check_intake import Check, ENGINE, bundle, describe, saved
from rebuild import ARCHIVE_SHA, baseline, check, dates_us, digest, history


def fixtures():
    prior = None
    snapshots = []
    for label, end, count in [("seed", "2026-07-17", 263), ("later", "2026-07-20", 264)]:
        folder = BASE / "fixtures" / label
        prices = (folder / "Prices.csv").read_bytes()
        sessions = (folder / "Sessions.csv").read_bytes()
        cert = (folder / "Certification.json").read_bytes()
        record = json.loads(cert)
        check(record["first"] == "2025-07-01" and record["last"] == end, "dates")
        check(record["prices_sha256"] == digest(prices) and record["sessions_sha256"] == digest(sessions), "CSV hashes")
        check(record["kind"] == "invented" and record["permission"] == "invented-only", "fixture warning")
        check(record["previous_certificate_sha256"] == prior, "certificate linkage")
        first, last = date.fromisoformat(record["first"]), date.fromisoformat(end)
        opens = set(dates_us(first, last))
        lines = ["Date,Status"]
        for i in range((last-first).days+1):
            d = str(first + timedelta(days=i))
            lines.append(d + (",OPEN" if d in opens else ",CLOSED"))
        check(sessions.decode("ascii").splitlines() == lines, "session file")
        data = history(prices)
        check(set(data) == opens and len(data) == count, "fixture length")
        if snapshots:
            check(prices.startswith(snapshots[0]["prices"]) and sessions.startswith(snapshots[0]["sessions"]),
                  "invented snapshot revised")
        prior = digest(cert)
        snapshots.append(dict(prices=prices, sessions=sessions, data=data, pin=prior, end=end))
    return snapshots


def relabel(audit, seed, later):
    cases = {}
    with tempfile.TemporaryDirectory(dir=HERE, prefix="r") as tmp:
        for i, target in enumerate([seed, later, later, later]):
            where = Path(tmp) / str(i)
            p = target["prices"].decode("ascii").splitlines()
            s = target["sessions"].decode("ascii").splitlines()
            end = target["end"]
            if i >= 2:
                fields = p[1].split(",")
                p[1] = ",".join([fields[0], *(v+"0" for v in fields[1:])])
            if i == 3:
                end = "2026-07-21"
                fields = p[-1].split(",")
                fields[0] = end
                fields[1] = str(Decimal(fields[1])+Decimal(".01"))
                p.append(",".join(fields))
                s.append(end + ",OPEN")
            pin = bundle(where, "alias", supplied=True, prices=p, sessions=s, end=end, crlf=i > 0,
                         fields={"first": "2025-07-01"})
            stream = io.StringIO()
            with contextlib.redirect_stdout(stream):
                code = audit.run(describe("import", end, "alias", pin), root=where)
            message = json.loads(stream.getvalue())
            check(code == 2 and message["status"] == "withheld" and "invented example" in message["reason"]
                  and message["actions"] == 0 and not saved(where), "relabel response")
            cases[("known seed", "later with CRLF", "equivalent decimal padding", "additional session")[i]] = "withheld"
    return cases


def verify():
    audit = Check()
    raw, _ = baseline()
    seed, later = fixtures()
    checks = []
    replay = OUT / "replay" / "demo" / later["pin"] / seed["end"]
    for where, data, context, snap, end in [
        (OUT / "archive" / "2026-07-17", raw, "archive", None, "2026-07-17"),
        (OUT / "demo" / seed["end"], seed["data"], "invented seed", seed, seed["end"]),
        (OUT / "demo" / later["end"], later["data"], "invented extension", later, later["end"]),
        (replay, later["data"], "invented replay", later, seed["end"]),
    ]:
        audit.verify(where, data, end, context)
        result = json.loads((where / "Summary.json").read_bytes())
        receipt = json.loads((where / "Receipt.json").read_bytes())
        prefix = digest(seed["prices"]) if where == replay else (digest(snap["prices"]) if snap else ARCHIVE_SHA)
        check(result["through_as_of_lf_sha256"] == prefix == receipt["prices_lf_sha256"], "price prefix")
        check(result["source_sha256"] == (digest(snap["prices"]) if snap else ARCHIVE_SHA), "source hash")
        check(result["source_through"] == (snap["end"] if snap else end), "source coverage")
        if snap:
            check(result["certificate_sha256"] == receipt["certificate_sha256"] == snap["pin"], "bundle hash")
            check(receipt["calendar_lf_sha256"] == digest(snap["sessions"]), "calendar hash")
        if context == "invented extension":
            check(receipt["previous_seal"] == checks[-1]["seal"] and
                  receipt["previous_certificate_sha256"] == seed["pin"], "predecessor")
        checks.append(dict(**audit.comparisons[-1], seal=receipt["seal"], folder=where.relative_to(BASE).as_posix()))
    check(checks[1]["metrics_sha256"] == checks[3]["metrics_sha256"] != checks[2]["metrics_sha256"], "replay mismatch")
    check(checks[0]["metrics_sha256"] != checks[1]["metrics_sha256"], "demo and archive confounded")
    return {
        "test_sha256": digest(Path(__file__).read_bytes()), "intake_sha256": digest(ENGINE.read_bytes()),
        "reader_sha256": digest((HERE / "rebuild.py").read_bytes()),
        "helper_sha256": digest((HERE / "check_intake.py").read_bytes()),
        "renderer_sha256": digest((BASE / "daily_markdown.py").read_bytes()),
        "checked": checks, "known_example_relabel": relabel(audit, seed, later),
        "same_seed_and_replay": True, "unchanged_fixture_prefix": True,
        "historical_through": "2026-07-17", "later_market_observations_added": 0,
    }


if __name__ == "__main__":
    check(sys.version_info[:2] == (3, 12), "Python 3.12 required")
    evidence = verify()
    if len(sys.argv) == 2:
        check(re.fullmatch(r"Release[0-9]+\.json", sys.argv[1]), "receipt name")
        dest = HERE / sys.argv[1]
        data = (json.dumps(evidence, sort_keys=True, indent=2) + "\n").encode("ascii")
        if dest.exists():
            check(data == dest.read_bytes(), "receipt differs")
        else:
            with dest.open("xb") as f:
                f.write(data)
    print("Verified", len(evidence["checked"]), "reports and", len(evidence["known_example_relabel"]), "rejections")
