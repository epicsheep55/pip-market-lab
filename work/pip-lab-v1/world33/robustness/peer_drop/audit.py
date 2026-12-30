"""PIP-529. Offline structural audit only, without ranking or scoring new strategies."""
import ast
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal, localcontext
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CROSS = "teams/company_only/cross/"
HIST = "teams/historical_membership/"
FEES = ("standard", "stress")
SCOPE = "world33/robustness/Scope.md"


def _read(path, digest):
    data = (ROOT / path).read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("Changed input " + path)
    return data.decode("utf-8-sig")


def _sources():
    pins = {
        SCOPE: "c50ede0df6654c77338d07646e476f5070c21802688feebf922a539c9676172c",
        CROSS+"Evidence.json": "ba2cced099433c62aac5ab6740fdecee0a9a9380a0a5b3dea5590885ebb48f96",
    }
    _read(SCOPE, pins[SCOPE])
    receipt = json.loads(_read(CROSS+"Evidence.json", pins[CROSS+"Evidence.json"]))
    pins[CROSS+"Seal.json"] = receipt["seal"]
    files = json.loads(_read(CROSS+"Seal.json", receipt["seal"]))["files"]
    for name in ("Outcomes.csv", "Starts.csv"):
        pins[CROSS+name] = receipt["sha256"][name]
    for name in ("multi_asset/Adjusted.csv", HIST+"coverage.py", HIST+"Coverage.json",
                 CROSS+"Plan.md", "teams/company_only/Plan.md", "teams/company_universe/Plan.md"):
        pins[name] = files[name]
    for name in pins:
        if name.endswith("/Plan.md"):
            _read(name, pins[name])
    data = json.loads(_read(HIST+"Coverage.json", pins[HIST+"Coverage.json"]))
    assert data["archive_sha256"] == files["multi_asset/Daily.parquet"]
    assert data["script_sha256"] == pins[HIST+"coverage.py"]
    assert not receipt["unpriced_after_entry"]
    # Read the pinned literal only. Do not import the old program or its readers.
    tree = ast.parse(_read(HIST+"coverage.py", pins[HIST+"coverage.py"]))
    raw, = (n.value.func.value.value for n in tree.body if isinstance(n, ast.Assign)
            and n.targets[0].id == "COMPANIES")
    labels = raw.split()
    assert len(labels) == len(set(labels)) == data["companies"] == 128
    assert not set(labels).intersection(data["missing_controls"] + ["SPY", "QQQ"])
    return pins, data, set(labels)


def _records(pins, name):
    table = csv.DictReader(io.StringIO(_read(name, pins[name])))
    assert len(table.fieldnames) == len(set(table.fieldnames))
    for row in table:
        assert None not in row and None not in row.values()
        yield row


def _calendar(pins, data):
    by_month = defaultdict(list)
    days = []
    for row in _records(pins, "multi_asset/Adjusted.csv"):
        d = row["Date"]
        assert date.fromisoformat(d).weekday() < 5 and (not days or d > days[-1])
        for benchmark in ("SPY", "QQQ"):
            p = Decimal(row[benchmark])
            assert p.is_finite() and p > 0
        days.append(d)
        by_month[d[:7]].append(d)
    assert (days[0], days[-1]) == ("2014-12-31", "2026-07-17")
    assert len(days) == data["sessions"] == 2902 and data["last_date_counts"] == {days[-1]: 128}
    assert data["complete"] == 124 and len(data["incomplete"]) == 4
    for item in data["incomplete"].values():
        assert not item["internal_missing"] and item["last_within_window"] == days[-1]
        assert days.index(item["first_within_window"]) == item["total_missing"]
    months = list(by_month)[:-1]  # July 2026 is partial.
    assert [int(k[:4])*12+int(k[5:]) for k in months] == list(range(2015*12, 2026*12+7))
    expected = {}
    for i in range(13, len(months)-11):
        start = months[i]
        base = by_month[months[i-13]][-1]
        signal = by_month[months[i-1]][-1]
        omitted = sorted(t for t, g in data["incomplete"].items() if g["first_within_window"] > base)
        expected[start] = dict(ranking_base=base, prior_first=by_month[months[i-12]][0],
                               signal=signal, entry=by_month[start][0], end=by_month[months[i+11]][-1],
                               eligible=str(128-len(omitted)), missing_prior="+".join(omitted))
        if start.endswith("-01"):
            jan = data["january"][start[:4]]
            assert (jan["from_date"], jan["through_date"], jan["missing_prior"]) == (base, signal, omitted)
            assert jan["sessions"] == days.index(signal)-days.index(base)+1
    return expected


def run():
    if not __debug__:
        raise RuntimeError("Audit requires assertions")
    pins, data, labels = _sources()
    expected = _calendar(pins, data)
    leaders = {}
    for row in _records(pins, CROSS+"Starts.csv"):
        if row["months"] != "12" or row["group"] != "all":
            continue
        start, fee = row["start"], row["cost"]
        assert (start, fee) not in leaders and fee in FEES
        assert all(row[k] == v for k, v in expected[start].items())
        leaders[start, fee] = row["leaders"].split("+")
    assert len(leaders) == 2*len(expected)
    rows = defaultdict(dict)
    for row in _records(pins, CROSS+"Outcomes.csv"):
        if row["months"] != "12":
            continue
        key, ticker = (row["start"], row["cost"]), row["ticker"]
        assert key in leaders and ticker in labels and ticker not in rows[key]
        cash = Decimal(row["cash"])
        assert cash.is_finite() and cash > -1
        rows[key][ticker] = int(row["rank"]), cash
    sizes, omitted = Counter(), Counter()
    count = jan_count = january = 0
    with localcontext(prec=48):
        for start, calendar in expected.items():
            missing = set(filter(None, calendar["missing_prior"].split("+")))
            omitted.update(missing)
            eligible = labels - missing
            n = len(eligible)
            sizes[str(n)] += 1
            if start.endswith("-01"):
                jan_count += n
                january += 1
            for fee in FEES:
                group = rows[start, fee]
                assert group.keys() == eligible
                assert sorted(x[0] for x in group.values()) == list(range(1, n+1))
                assert sorted(group, key=lambda t: group[t][0])[:5] == leaders[start, fee]
            for ticker in eligible:
                rank, standard = rows[start, "standard"][ticker]
                other, stress = rows[start, "stress"][ticker]
                assert rank == other
                # Remove the $1 sale fee, replace both proportional charges, restore the fee.
                translated = (standard+1)*10005*9980/(9995*10020)-1
                assert abs(translated-stress) < Decimal("0.000001")
                count += 1
    assert (len(expected), january, count, jan_count) == (115, 10, 14494, 1259)
    assert sum(omitted.values()) == 128*len(expected)-count == 226
    gaps = {ticker: dict(first=g["first_within_window"], missing_sessions=g["total_missing"],
                         excluded_starts=omitted[ticker], first_start=next(
                             s for s in expected if ticker in rows[s, "standard"]))
            for ticker, g in data["incomplete"].items()}
    return dict(starts=len(expected), january_starts=january, rows_per_cost=count,
                january_rows_per_cost=jan_count, omitted_per_cost=sum(omitted.values()),
                january_omitted_per_cost=128*january-jan_count, eligibility=dict(sizes),
                gaps=gaps, fee_pairs=count, rank_pairs=count, pins=pins)


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2, allow_nan=False))
