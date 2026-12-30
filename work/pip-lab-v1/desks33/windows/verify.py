"""Offline scheduled-time checks. No price, observation, execution or order source."""
from collections import Counter
from datetime import UTC, date, datetime, time, timedelta
from hashlib import sha256
from pathlib import Path
import json
import runpy

HERE = Path(__file__).resolve().parent
WORLD = HERE.parents[1]/"world33"
CALENDARS = {
    2026: ("validation/sessions.py", "2efd07238fd4091e8188bea1b6812e1ae445333ea1ac3a79f1442529d1b7f553"),
    2027: ("year_turn/sessions.py", "82ac8694b415ba48aca034a11ae9b1dff97bd9bccb66524a233d689b62f09201"),
}
WINDOWS = "ce127388b80471329c378ea81a249a933b1c647d432bb23ed43c4438c5c632ab"


def pinned(path, digest):
    if sha256(path.read_bytes()).hexdigest() != digest:
        raise ValueError("Changed calendar dependency")
    return runpy.run_path(str(path))


def iso(stamp):
    return stamp.isoformat().replace("+00:00","Z")


def check():
    if not __debug__:
        raise ValueError("Enable assertions")
    window = pinned(HERE/"windows.py",WINDOWS)["session_window"]
    calendars = {year:pinned(WORLD/name,pin)["session"] for year,(name,pin) in CALENDARS.items()}
    expected_counts = {"US":{2026:251,2027:251}, "IL":{2026:244,2027:246}}
    totals, probes = {}, 0
    for country in ("US","IL"):
        sessions = []
        years = Counter()
        for year, session in calendars.items():
            for index in range(365):
                day = date(year,1,1)+timedelta(days=index)
                prior = session(country,day.isoformat())
                at_midnight = window(country,day.isoformat()+"T00:00:00Z")
                assert bool(prior) == (at_midnight["day"] == day.isoformat())
                if not prior:
                    continue
                local = datetime.fromisoformat(prior["end_local"])
                nominal = time(9,30) if country == "US" else time(9,59)
                start = datetime.combine(day, nominal, local.tzinfo).astimezone(UTC)
                end = datetime.fromisoformat(prior["end_utc"])
                assert at_midnight["start_utc"] == iso(start)
                assert at_midnight["end_utc"] == prior["end_utc"]
                assert at_midnight["session_kind"] == prior["session_kind"]
                assert start < end
                sessions.append((start,end))
                years[year] += 1
        assert dict(years) == expected_counts[country]
        totals[country] = sum(years.values())
        # Move an observation forward over every opening. The result can never move back.
        for index,(start,end) in enumerate(sessions):
            later = sessions[index+1] if index+1 < len(sessions) else None
            for observed in (start-timedelta(microseconds=1),start,start+timedelta(microseconds=1),
                             start+(end-start)/2,end,end+timedelta(hours=1)):
                expected = (start,end) if observed < start else later
                decision = window(country,iso(observed))
                if expected is None:
                    assert decision["status"] == "out_of_scope" and decision["day"] is None
                else:
                    assert decision["status"] == "scheduled"
                    assert observed < expected[0]
                    assert (decision["start_utc"],decision["end_utc"]) == tuple(map(iso, expected))
                    assert decision["day"] == expected[0].date().isoformat()
                probes += 1
    # One fabricated two-source decision. The later receipt, not the announcement,
    # determines when all required information was available.
    publication = "2026-12-24T14:28:00Z"
    receipts = ("2026-12-24T14:29:58.800Z","2026-12-24T14:30:00.000001Z")
    latest = max(receipts,key=datetime.fromisoformat)
    assert window("US",publication)["day"] == "2026-12-24"
    assert window("US",latest)["day"] == "2026-12-28"
    assert window("IL","2027-01-01T07:58:59.999999Z")["day"] == "2027-01-01"
    actual = window("IL","2027-01-01T07:59:00Z")
    assert actual["day"] == "2027-01-04"
    actual["day"] = "invalid"
    assert window("IL","2027-01-01T07:59:00Z")["day"] == "2027-01-04"
    evidence = {}
    for team in ("overlap","critic"):
        evidence[team] = runpy.run_path(str(HERE/team/"verify.py"))["check"](window)
    return dict(market_days=1460,scheduled=totals,full_session_probes=probes,
                independent=evidence,observed_prices=0,fills=0,research_only=True)


if __name__ == "__main__":
    print(json.dumps(check(),sort_keys=True))
