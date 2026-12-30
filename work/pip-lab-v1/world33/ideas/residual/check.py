"""Independent PIP-528 historical panel check. No prices or daily records exported."""
import csv
from datetime import date
from fractions import Fraction as F
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
NAMES = "COST GOOGL JNJ JPM KO NVDA WMT XOM".split()
PLANS = ("actual_funds ai_growth companies company_only company_price_source company_universe "
         "daily_verifier defensive_companies fund_reality global_rotation il_funds index_levels "
         "index_trend long_market market_winners multi_stability payout_funds profitable_companies "
         "sectors_us stock_daily stock_selection us_actions world_rotation").split()


def read(path, digest):
    raw = (LAB / path).read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Changed evidence " + path)
    return raw


def archive():
    read("world33/ideas/Plan.md", "af17f544f97cc1eea8eb98399233e7b08694f8f2c52ffb1afb2989c9efad2301")
    read("world33/Contract.md", "6f22667d3ff60890aed4536e9db1728a0eeda68e2ebf02fcf5fbf519906034c3")
    scope = ["companies/Plan.md","multi_asset/Portfolio.md","multi_asset/Source.md"]
    scope.extend(f.relative_to(LAB).as_posix() for n in PLANS for f in (LAB/"teams"/n).glob("*Plan.md"))
    listing = "".join(f"{s} {sha256((LAB/s).read_bytes()).hexdigest()}\n" for s in sorted(scope))
    assert len(scope) == 33 and sha256(listing.encode()).hexdigest() == "2f629142219662921d97e6e2197af9d233d2a99b3a19d97990bc7a817269d89a"
    seal = json.loads(read("teams/stock_selection/Seal.json",
                           "ced2fc170985fcce493bcd9b6cbd5ca1efb21ebc307c95cbd3925629488ea790"))
    names = read("teams/stock_selection/Plan.md",seal["files"]["Plan.md"])
    assert (", ".join(NAMES[:-1])+" and "+NAMES[-1]).encode() in names
    lock = json.loads(read("multi_asset/Lock.json",
                           "c3810abb8d0ad46a6abb8193e8edc2527f8957100e0d327be19ff9678b564475"))["files"]
    meta = json.loads(read("multi_asset/Source.json",lock["multi_asset/Source.json"]))
    terms = read("multi_asset/Source.md",meta["plan"])
    assert b"Local private research only" in terms and b"Do not redistribute" in terms
    source = "multi_asset/Adjusted.csv"
    assert meta["daily_sha256"] == lock[source] and meta["columns"] == 24
    table = csv.reader(read(source,lock[source]).decode("ascii").splitlines())
    header = next(table)
    assert header == ["Date", *meta["symbols"]] and len(header) == len(set(header)) == 25
    indices = [header.index(s) for s in NAMES]
    groups = [[], []]
    dates = []
    for row in table:
        assert len(row) == len(header)
        day = date.fromisoformat(row[0])
        assert day.weekday() < 5 and (not dates or day > dates[-1])
        dates.append(day)
        if date(2016,1,1) <= day <= date(2026,6,30):
            values = tuple(F(row[i]) if row[i] else None for i in indices)
            groups[int(day.year >= 2021)].append((day, values))
    assert len(dates) == meta["sessions"] == 2902
    assert dates[0].isoformat() == meta["begin"] == "2014-12-31"
    assert dates[-1].isoformat() == meta["end"] == "2026-07-17"
    return groups


def slice_stats(rows):
    differences = []
    gaps = missing = all_tied = tied_leaders = 0
    for (d0, p0), (d1, p1), (d2, p2) in zip(rows, rows[1:], rows[2:]):
        if not (1 <= (d1-d0).days <= 7 and 1 <= (d2-d1).days <= 7):
            gaps += 1
            continue
        if any(x is None or x <= 0 for x in p0+p1+p2):
            missing += 1
            continue
        # Subtracting the median cancels the common -1 in each return.
        today = [b/a for a,b in zip(p0,p1)]
        tomorrow = [c/b for b,c in zip(p1,p2)]
        m, n = median(today), median(tomorrow)
        lead = [abs(x-m) for x in today]
        top = max(lead)
        chosen = [abs(y-n) for x,y in zip(lead,tomorrow) if x == top]
        peers = [abs(y-n) for x,y in zip(lead,tomorrow) if x < top]
        if not peers:
            all_tied += 1
            continue
        tied_leaders += len(chosen) > 1
        differences.append(100*(sum(chosen)/len(chosen)-sum(peers)/len(peers)))
    counts = dict(sessions=len(rows), triples=len(rows)-2, date_gap=gaps, missing=missing,
                  all_tied=all_tied, multi_leader=tied_leaders)
    assert counts["triples"] == len(differences)+gaps+missing+all_tied
    return counts, differences


def decimal12(q):
    units = round(q*10**12)
    whole, tail = divmod(abs(units), 10**12)
    return ("-" if units < 0 else "") + f"{whole}.{tail:012d}"


def summary(counts, differences):
    total = len(differences)
    assert total > 0
    wins = sum(x>0 for x in differences)
    ties = differences.count(0)
    # Bound the mean using exact integer floors per date. Both endpoints must
    # round identically. The interval spans at most 10^-26 percentage points.
    scale = 10**26
    low = F(sum(x.numerator*scale // x.denominator for x in differences), total*scale)
    high = low + F(1,scale)
    assert decimal12(low) == decimal12(high) and (low > 0 or high <= 0)
    return dict(counts, eligible=total, wins=wins, ties=ties, losses=total-wins-ties,
                mean_gap_pp=decimal12(low), win_pct=decimal12(F(wins*100,total)),
                passed=low > 0 and 2*wins > total)


def check():
    if not __debug__:
        raise RuntimeError("Run without optimization")
    (a, first), (b, second) = map(slice_stats, archive())
    out = dict(early=summary(a,first), late=summary(b,second),
               pooled=summary({k:a[k]+b[k] for k in a},first+second))
    out["passed"] = out["early"]["passed"] and out["late"]["passed"]
    return out


if __name__ == "__main__":
    result = check()
    if result != json.loads((HERE/"Results.json").read_bytes()):
        raise SystemExit("Historical diagnostic differs")
    print(json.dumps(result, sort_keys=True))
