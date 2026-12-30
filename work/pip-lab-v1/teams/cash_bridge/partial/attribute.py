"""Post-result dollar decomposition for single-fund controls. No strategy engine imported."""
from collections import defaultdict
import csv
from datetime import datetime, timezone
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
PRICE = ROOT / "multi_asset/Adjusted.csv"
TARGET = ROOT / "multi_asset/results/Targets.csv"
LEDGER = HERE / "Months.csv.gz"
PAIRS = HERE / "Pairs.csv"
PIN = HERE / "AttributionSeal.json"
TOL = .00001
DELTA = []


def require(test, msg):
    if not test:
        raise ValueError(msg)


def check(actual, expected):
    err = abs(actual - expected)
    require(err < TOL, (actual, expected, err))
    DELTA.append(err)


def pack(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("ascii")


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def inputs():
    old = json.loads((HERE / "Seal.json").read_bytes())
    prior = json.loads((HERE / "Summary.json").read_bytes())
    require(sha(HERE/"Summary.json") == "14cd2aa1ce6b47d74c0a1fc9788392cc22e3946b0cc53da681e5f789c0883b0f",
            "changed original result")
    require(sha(HERE/"Seal.json") == prior["seal"], "changed original seal")
    for p in (PRICE, TARGET):
        require(sha(p) == old["inputs"][p.relative_to(ROOT).as_posix()], p.name)
    for p in (LEDGER, PAIRS):
        require(sha(p) == prior["files"][p.name], p.name)
    return {p.relative_to(ROOT).as_posix(): sha(p)
            for p in (PRICE, TARGET, LEDGER, PAIRS, HERE/"Attribution.md", HERE/"attribute.py")}


def output(path, blob):
    if not path.exists():
        with path.open("xb") as f:
            f.write(blob)
    require(path.read_bytes() == blob, "output changed")
    return sha(path)


def table(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="ascii", newline="") as f:
        yield from csv.DictReader(f)


def save(name, data):
    buf = io.StringIO()
    w = csv.DictWriter(buf, data[0].keys(), lineterminator="\n")
    w.writeheader()
    for row in data:
        w.writerow({k: round(v, 9) if type(v) == float else v for k, v in row.items()})
    return output(HERE/name, buf.getvalue().encode("ascii"))


def eligible(r):
    return (r["strategy"] in ("spy", "qqq") and r["start"] == "2017-01" and
            r["shock"] == "steady" and r["omit"] == "none")


def label(r):
    return (r["strategy"], r["cost"], r["contribution"])


def split(stream, days):
    result = {}
    opening = reserved = prior_sales = 0
    symbol = stream[0]["strategy"].upper()
    rate = .0005 if stream[0]["cost"] == "standard" else .002
    previous = 1.
    for row in stream:
        month = row["month"]
        one, four, close = (float(days[month][i][symbol]) for i in (0, 3, -1))
        require(row["sales"] == row["sweep_sales"], "intramonth sale")
        require(row["buys"] in ("0", "1") and row["sales"] in ("0", "1"), "ticket count")
        arrival = row["buy_session"]
        require((row["buys"] == "0" and arrival == "") or
                (row["buys"] == "1" and arrival in ("1", "4")), "buy date")
        purchase = (float(row["purchase_cost"]) - int(row["buys"])) / (1+rate)
        sale = (float(row["sale_proceeds"]) + int(row["sales"])) / (1-rate)
        early = opening*(four/previous-1)
        if arrival == "1":
            early += purchase*(four/one-1)
        at_four = opening + purchase + early
        late = at_four*(close/four-1)
        final = float(row["exposure"])
        check(at_four + late - sale, final)
        exit_cost = float(row["exit_fees_reserved"])
        check(early+late, float(row["gain"])+float(row["fees"])+exit_cost-reserved)
        result[month] = (early, late, prior_sales)
        previous, opening, reserved, prior_sales = close, final, exit_cost, int(row["sales"])
    require(len(result) == 114 and opening == reserved == 0., "calendar or terminal balance")
    return result


def run():
    require(inputs() == json.loads(PIN.read_bytes())["inputs"], "changed design")
    days = defaultdict(list)
    for row in table(PRICE):
        if "2017-01" <= row["Date"][:7] <= "2026-06":
            days[row["Date"][:7]].append(row)
    count = 0
    for row in table(TARGET):
        if row["strategy"] in ("spy", "qqq") and row["month"] in days:
            require(row["symbol"] == row["strategy"].upper() and float(row["weight"]) == 1, "single asset")
            count += 1
    require(count == 228 and len(days) == 114, "timeline")
    groups = defaultdict(list)
    for row in table(LEDGER):
        if eligible(row):
            groups[label(row), row["policy"]].append(row)
    monthly, summary = [], []
    for row in table(PAIRS):
        if not eligible(row):
            continue
        keys = {k: row[k] for k in ("strategy", "cost", "contribution")}
        a, b = (split(groups[label(row), policy], days) for policy in ("bridge", "partial"))
        sub = []
        for m in days:
            early, late = (b[m][i]-a[m][i] for i in (0, 1))
            sub.append(dict(**keys, month=m, full_prior_sale=a[m][2], gross_through_four=early,
                            gross_later=late, gross_difference=early+late))
        monthly.extend(sub)
        first = sum(r["gross_through_four"] for r in sub)
        rest = sum(r["gross_later"] for r in sub)
        sold = [r for r in sub if r["full_prior_sale"]]
        during = sum(r["gross_through_four"] for r in sold)
        fees = float(row["fees_saved"])
        check(first+rest, float(row["gross_gain_difference"]))
        check(first+rest+fees, float(row["net_gain_difference"]))
        summary.append(dict(**keys, prior_sale_months=len(sold), early_after_sale=during,
                            early_other=first-during, gross_through_four=first, gross_later=rest,
                            gross_difference=first+rest, fees_saved=fees, net_difference=first+rest+fees))
    require(len(monthly) == 912 and len(summary) == 8 and len(groups) == 16, "path count")
    receipts = {"MonthlyAttribution.csv": save("MonthlyAttribution.csv", monthly),
                "Attribution.csv": save("Attribution.csv", summary)}
    result = dict(seal=sha(PIN), checks=len(DELTA), largest_difference=max(DELTA), files=receipts)
    print(output(HERE/"Attribution.json", pack(result)), result)


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode, "Python 3.12 -B required")
    if sys.argv[1:] == ["seal"]:
        require(not PIN.exists(), "already frozen")
        print(output(PIN, pack(dict(utc=datetime.now(timezone.utc).isoformat(), inputs=inputs()))))
    else:
        require(len(sys.argv) == 1, "unsupported option")
        run()
