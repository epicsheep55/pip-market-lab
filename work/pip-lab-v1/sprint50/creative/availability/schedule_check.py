"""Compare every sealed nomination using exact relative returns from public archives."""
import csv
from datetime import datetime, timedelta
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from source_check import audit, LEFT, RIGHT, HOUR, checked

EXPECTED = "5682afa730034633b594286e23817004e7934b28c781f2634b4d19388da0fd2b"


def select(sol_early, sol_late, btc_early, btc_late):
    return btc_late / btc_early < sol_late / sol_early < 1


def schedule():
    bars, src = audit()
    assert json.loads((HERE / "Source.json").read_bytes()) == src
    plan = json.loads((HERE.parent / "Preflight.json").read_bytes())
    assert plan["calendar"] == EXPECTED
    raw = checked(HERE.parent / "Decisions.csv", EXPECTED)
    reader = csv.DictReader(io.StringIO(raw.decode("ascii")))
    assert reader.fieldnames == ["decision", "status", "sol0", "sol1", "btc0", "btc1", "select"]
    rows = list(reader)
    assert len(rows) == 70
    d = LEFT + timedelta(days=(7 - LEFT.weekday()) % 7)
    decisions = {}
    for row in rows:
        assert datetime.fromisoformat(row["decision"]) == d
        history = [d - timedelta(weeks=1) - HOUR + i * HOUR for i in range(169)]
        expected = "warmup" if min(history) < LEFT else "horizon" if d + 73 * HOUR >= RIGHT else "eligible"
        assert row["status"] == expected
        fields = ["sol0", "sol1", "btc0", "btc1"]
        if expected != "eligible":
            assert all(row[k] == "" for k in fields + ["select"])
        else:
            assert max(history) + HOUR == d
            assert all(t in bars[s] for t in history for s in ("BTC", "SOL"))
            before = tuple(Fraction(bars[sym][t][4]) for sym in ("SOL", "BTC")
                           for t in (history[0], history[-1]))
            assert tuple(Fraction(row[k]) for k in fields) == before
            decisions[d] = select(*before)
            assert row["select"] == str(int(decisions[d]))
        d += timedelta(days=7)
    assert d >= RIGHT and d - timedelta(days=7) < RIGHT
    assert not select(*map(Fraction, (100, 90, 200, 180)))  # equal loss
    assert not select(*map(Fraction, (100, 100, 200, 180)))  # flat SOL
    assert select(*map(Fraction, (100, 91, 200, 180)))
    count = sum(decisions.values())
    assert plan["checked_schedules"]["candidate"]["nonblank"] == count
    assert plan["checked_schedules"]["monday"]["nonblank"] == len(decisions)
    report = dict(decisions_sha256=EXPECTED, schedule_check_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                  calendar=len(rows), eligible=len(decisions), excluded=len(rows)-len(decisions),
                  matched_endpoints=len(decisions) * 4, matched_169_hour_windows=len(decisions) * 2,
                  nominations=count, abstentions=len(decisions) - count,
                  nominated_dates=[d.date().isoformat() for d, selected in decisions.items() if selected])
    return bars, decisions, report


if __name__ == "__main__":
    _, _, data = schedule()
    dest = HERE / "Schedule.json"
    report = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("ascii")
    if sys.argv[1:] == ["--save"]:
        with dest.open("xb") as out:
            out.write(report)
    else:
        assert sys.argv[1:] == []
    assert dest.read_bytes() == report
    print(report.decode("ascii"))
