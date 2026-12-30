"""Offline sensitivity of the prior ranking, with no outsider price downloads."""
import csv
import datetime
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEAMS = HERE.parents[1]
sys.path.insert(0, str(TEAMS / "historical_membership"))
import coverage as panel


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_csv(path):
    with path.open(encoding="utf8", newline="") as stream:
        return list(csv.DictReader(stream))


def check():
    assert sys.version_info[:2] == (3, 12)
    signals = TEAMS / "company_only/results/Signals.csv"
    outsiders = HERE / "Issuers.csv"
    prices = panel.BASE / "Daily.parquet"
    assert sha(prices) == panel.SHA
    labels = panel.COMPANIES
    assert len(set(labels)) == len(labels) == 128
    rows = read_csv(outsiders)
    date = datetime.date.fromisoformat
    outsider_labels = {r["ticker"] for r in rows}
    assert not (set(labels) & outsider_labels)
    con, table = panel.source.open_file()
    try:
        assert not (set(table.columns) & outsider_labels)
        columns = ",".join(f'"{s}"' for s in ["Date"] + labels)
        history = table.project(columns).filter(
            """"Date" BETWEEN DATE '2014-12-31' AND DATE '2019-12-31'""").order('"Date"').fetchall()
    finally:
        con.close()
    days = [d for d in panel.source.session_set() if "2014-12-31" <= d <= "2019-12-31"]
    assert [row[0].date().isoformat() for row in history] == days
    details = []
    for signal in read_csv(signals):
        year = signal["signal"][:4]
        if signal["group"] != "all" or not ("2015" <= year <= "2019"):
            continue
        observed = history[days.index(signal["begin"]):days.index(signal["signal"]) + 1]
        assert len(observed) == int(signal["sessions"])
        original = {}
        for col, ticker in enumerate(labels, 1):
            if all(row[col] and row[col] > 0 and math.isfinite(row[col]) for row in observed):
                original[ticker] = 100 * (observed[-1][col] / observed[0][col] - 1)
        assert len(original) == int(signal["eligible"]) == 124

        def first_five(names):
            combined = original | names
            return sorted(combined, key=lambda k: (-combined[k], k))[:5]

        leaders = first_five({})
        assert leaders == signal["top"].split("+")
        central, low, full, evidence = {}, {}, {}, {}
        for r in rows:
            if r["year"] != year:
                continue
            ticker = r["ticker"]
            assert ticker not in central
            assert r["first_index_session"] <= signal["signal"] < signal["effective"] < r["filed"]
            a, b, unit = [float(r[k]) for k in ("opening_index", "closing_index", "display_unit")]
            central[ticker] = 100 * (b / a - 1)
            low[ticker] = 100 * ((b - unit) / (a + unit) - 1)
            assert low[ticker] > original[leaders[-1]]
            if r["first_index_session"] <= signal["begin"]:
                full[ticker] = low[ticker]
            evidence[ticker] = dict(percent=round(central[ticker], 6), adverse=round(low[ticker], 6),
                                    full_member=ticker in full,
                                    days_after_entry=(date(r["filed"]) - date(signal["effective"])).days)

        def displaced(values):
            return [s for s in leaders if s not in first_five(values)]

        assert displaced(central) == displaced(low)
        assert displaced(full)
        details.append(dict(year=year, start=signal["begin"], end=signal["signal"],
                            entry=signal["effective"], sessions=len(observed),
                            leaders={s:round(original[s], 6) for s in leaders}, outsiders=evidence,
                            conditional=first_five(central), removed=displaced(central),
                            removed_if_full_members_only_for_additions=displaced(full)))
    assert [r["year"] for r in details] == list(map(str, range(2015, 2020)))
    assert sum(len(r["outsiders"]) for r in details) == len(rows)
    return dict(purpose="Conditional additions to the survivor panel. Full daily eligibility remains unverified.",
                python=sys.version.split()[0], hashes={p.name:sha(p) for p in [
                    Path(__file__), HERE / "Plan.md", outsiders, signals, prices, panel.BASE / "source.py",
                    TEAMS / "historical_membership/coverage.py"]}, results=details)


if __name__ == "__main__":
    print(json.dumps(check(), indent=2))
