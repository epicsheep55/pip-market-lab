"""Independent exact-fraction replay. Python 3.12, no package installs or network."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from datetime import date, timedelta
from fractions import Fraction as Q
from math import prod
from pathlib import Path

CHECK = Path(__file__).resolve().parent
ROOT = CHECK.parent
OLD = ROOT.parent / "published_leaders"
YEARS = range(2016, 2026)
SPENDING = range(2021, 2026)
START, TICKET, BILL = Q(40_000), 25, 4_000
RATES = {"standard": Q(1, 2000), "higher": Q(1, 500)}
STOCK = ("three", "three_cash", "five_or_three")
RULES = STOCK + ("index", "cash")
ROSTER = dict(zip(YEARS, [
    row.split() for row in (
        "NFLX AMZN ATVI", "NVDA OKE FCX CSC AMAT", "ALGN NRG FSLR VRTX MU",
        "AMD ABMD TRIP AAP FTNT", "AMD LRCX KLAC TGT CMG", "TSLA ETSY CARR NVDA PYPL",
        "DVN MRO FTNT SBNY F", "OXY CEG HES", "NVDA META PANW RCL AMD",
        "PLTR VST NVDA GEV AXON",
    )
], strict=True))
ADDED = {2016: ("first", "2015-12-23"), 2023: ("second", "2022-12-29")}
PRICE = {}
DAYS = {}
FILES = {}


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def table(p):
    FILES[p.relative_to(ROOT.parent).as_posix()] = sha(p)
    with p.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def verify_locks():
    for base, filename in ((CHECK, "Start.json"), (ROOT, "Freeze.json")):
        receipt = json.loads((base / filename).read_text(encoding="utf-8-sig"))
        for name, digest in receipt["sha256"].items():
            assert sha(base / name) == digest, name
    for name in ("early", "middle", "recent"):
        base = OLD / name
        lock = json.loads((base / "SelectionLock.json").read_text(encoding="utf-8-sig"))
        assert sha(base / "Selections.csv") == lock["sha256"]


def last_close(year):
    d = date(year, 12, 31)
    return d - timedelta(days=max(0, d.weekday() - 4))


def check_date(year, publication):
    d = date.fromisoformat(publication)
    if not (date(year - 1, 12, 1) <= d <= date(year - 1, 12, 29) and d < last_close(year - 1)):
        raise ValueError(f"Invalid publication for {year}: {d}")


def factor(r, edge):
    if r.get("method") == "missing":
        raise ValueError("An unavailable sale cannot be assigned a factor.")
    delta = edge * Q(r["precision"]) / 2
    if r.get("method", "annual") == "annual":
        return 1 + (Q(r["percent"]) + delta) / 100
    assert r["method"] in ("ratio", "graph")
    return (Q(r["end"]) + delta) / (Q(r["start"]) - delta)


def ingest():
    verify_locks()
    for row in table(OLD / "Index.csv"):
        year = int(row["year"])
        assert year in YEARS and year not in DAYS
        DAYS[year] = (row["start"], row["end"])
        assert DAYS[year] == tuple(last_close(y).isoformat() for y in (year-1, year))
        PRICE[year, "index"] = [factor(row, d) for d in (-1, 0, 1)]
    assert sorted(DAYS) == list(YEARS)
    dates, holes = {}, set()
    for block in ("early", "middle", "recent"):
        picks = table(OLD / block / "Selections.csv")
        results = table(OLD / block / "Outcomes.csv")
        for selection, outcome in zip(picks, results, strict=True):
            assert all(selection[k] == outcome[k] for k in ("signal_year", "rank", "ticker"))
            year, rank = int(selection["signal_year"])+1, int(selection["rank"])
            if year in ADDED:
                assert not selection["ticker"] and outcome["method"] == "missing"
                holes.add((year, rank))
                continue
            if selection["as_of"]:
                assert selection["as_of"] <= selection["published"]
            assert selection["url"].startswith("https://")
            add_result(outcome, year, selection["published"], dates)
    assert holes == {(y,i) for y in ADDED for i in range(1,6)}
    for year, (directory, publication) in ADDED.items():
        new = table(ROOT / directory / "Outcomes.csv")
        assert len(new) == 3
        for result in new:
            add_result(result, year, publication, dates)
    assert sum(map(len, ROSTER.values())) == len(dates) == 46
    assert len(PRICE) == 56
    for year in YEARS:
        assert len({d for (y, r), d in dates.items() if y == year}) == 1
        for ticker in ROSTER[year] + ["index"]:
            lo, mid, hi = PRICE[year,ticker]
            assert 0 < lo < mid < hi
    return {y: dates[y,1] for y in YEARS}


def add_result(row, year, publication, dates):
    assert int(row["signal_year"]) == year-1
    rank, ticker = int(row["rank"]), row["ticker"]
    assert (year,rank) not in dates and (year,ticker) not in PRICE
    assert 1 <= rank <= len(ROSTER[year]) and ROSTER[year][rank-1] == ticker
    check_date(year, publication)
    assert row["source"].startswith("https://")
    dates[year,rank] = publication
    PRICE[year,ticker] = [factor(row, d) for d in (-1,0,1)]


def basket(rule, year):
    if rule == "cash":
        return 1, []
    if rule == "index":
        return 1, ["index"]
    return (3 if rule == "three" else 5), ROSTER[year][:(5 if rule == "five_or_three" else 3)]


def unit(budget, rate, f):
    # Decompose the ticket into a gain on the full budget and forgone growth
    # on its fixed fee. Calculate fees independently from the two notionals.
    if budget < TICKET * (1 + rate) + 1:
        return Q(0), Q(0), 0
    multiplier = f * (1-rate)/(1+rate)
    delta = budget * (multiplier-1) - (multiplier+1)
    amount = (budget-1)/(1+rate)
    fees = 2 + rate * amount * (1+f)
    assert delta == (f-1) * amount - fees
    return delta, fees, 1


def update(rule, rate, year, opening, skip=None, edge=1):
    n, names = basket(rule, year)
    end, charges, trips = opening, Q(0), 0
    for symbol in names:
        if symbol == skip:
            continue
        diff, fee, count = unit(opening/n, rate, PRICE[year,symbol][edge])
        end += diff
        charges += fee
        trips += count
    return end, charges, trips


def path(rule, rate, exclusion=None, edge=1):
    current = START
    ledger = {}
    for year in YEARS:
        if exclusion == year:
            ledger[year] = current, current, Q(0), 0
            continue
        skip = exclusion[year] if isinstance(exclusion, dict) else exclusion
        after, costs, trades = update(rule, rate, year, current, skip, edge)
        ledger[year] = current, after, costs, trades
        current = after
    return ledger


def final(rule, rate, exclusion):
    return path(rule,rate,exclusion)[2025][1]


def hardest(rule, rate, history):
    tickers = sorted({t for y in YEARS for t in basket(rule, y)[1]})
    winners = {y: min(basket(rule,y)[1], key=lambda t: (-PRICE[y,t][1],t)) for y in YEARS}
    leading = min(tickers, key=lambda s: final(rule, rate, s))
    highest_pct = max(YEARS,key=lambda y:history[y][1]/history[y][0])
    highest_usd = max(YEARS,key=lambda y:history[y][1]-history[y][0])
    return {
        "each_year": (" ".join(winners.values()), final(rule, rate, winners)),
        "issuer": (leading, final(rule, rate, leading)),
        "percent_year": (str(highest_pct), final(rule, rate, highest_pct)),
        "dollar_year": (str(highest_usd), final(rule, rate, highest_usd)),
    }


def reserve(rule, rate, savings, minimum):
    current, first_miss, paid_total = savings, None, 0
    ledger, gains = [], Q(0)
    for year in SPENDING:
        available, count = current, 0
        for month in range(1, 13):
            if available - BILL >= minimum:
                available -= BILL
                count += 1
            elif first_miss is None:
                first_miss = f"{year}-{month:02d}"
        next_value, costs, _ = update(rule, rate, year, available)
        ledger.append((year,savings,current,count*BILL,count,available,costs,next_value))
        gains += next_value - available
        paid_total += count*BILL
        current = next_value
    assert current + paid_total == savings + gains
    return ledger, {"first_miss":first_miss, "bills":paid_total//BILL,
        "final":money(current),"restored":current>=savings,
        "principal_restored":current>=START,"investment_profit":money(gains)}


def money(x):
    return f"{float(x):.2f}"


def check_guards():
    for func, args in ((check_date,(2017,"2016-12-30")), (check_date,(2018,"2018-01-02")), (factor,({"method":"missing"},0))):
        try:
            func(*args)
        except ValueError:
            pass
        else:
            raise AssertionError("guard did not fire")
    for r in RATES.values():
        threshold = TICKET*(1+r)+1
        assert unit(threshold-Q(1,10000),r,1) == (0,0,0)
        assert unit(threshold,r,1) == (-(2+50*r),2+50*r,1)


def ceiling(rule, rate, history, edge):
    """Solve terminal equality with a twelve-month reserve taken before each reset."""
    savings = history[2020][1]
    slopes = {}
    rescue_cap = 5 * (1 + TICKET*(1+rate))
    for year in SPENDING:
        slots, names = basket(rule,year)
        factors = [PRICE[year,t][edge] for t in names]
        slopes[year] = (slots - len(names) + sum(factors)*(1-rate)/(1+rate))/slots
        rescue_cap *= max([Q(1)] + factors)
    # If a larger budget causes a minimum-order skip, every active ticket
    # that year is skipped. Even this generous gross cap cannot restore savings.
    assert rescue_cap < savings
    sensitivity = 12 * sum(prod(slopes[y] for y in SPENDING if y >= k) for k in SPENDING)
    m = (history[2025][1] - savings) / sensitivity
    assert m >= 0
    cents = int(m*100)

    def replay(monthly):
        wealth = savings
        minimum = savings
        for year in SPENDING:
            invest = wealth - 12*monthly
            assert invest >= 0
            minimum = min(minimum,invest)
            wealth, _, traded = update(rule, rate, year, invest, edge=edge)
            assert traded == len(basket(rule,year)[1])
        return wealth, minimum

    assert replay(m)[0] == savings
    at, smallest = replay(Q(cents,100))
    over, _ = replay(Q(cents+1,100))
    assert at >= savings > over
    return {"monthly":money(Q(cents,100)), "savings":money(savings),
            "end":money(at),"end_plus_one_cent":money(over),
            "min_reinvested":money(smallest),"skip_cap":money(rescue_cap),
            "lost_end_value_per_dollar":round(float(sensitivity),8)}


def expected_outputs():
    rows = {filename:{} for filename in ("Annual","Omit","Bills","Hold","Eight","Withhold")}
    results = {}
    for label,r in RATES.items():
        index_growth = Q(1)
        for year in YEARS:
            index_growth *= PRICE[year,"index"][1]
            rows["Hold"][label,year] = (START, START+unit(START,r,index_growth)[0])
        for rule in RULES:
            key = (rule,label)
            lower,base,upper = [path(rule,r,edge=e) for e in range(3)]
            fresh_hits,carry_hits = [],[]
            for year in YEARS:
                fees, trades = base[year][2:]
                opening, end = base[year][:2]
                if end - opening >= 48_000:
                    carry_hits.append(year)
                rows["Annual"][*key,"carry",year] = (opening,fees,end,end-opening,
                    lower[year][1],upper[year][1],int(end-opening>=48000),trades)
                fresh = [update(rule,r,year,START,edge=e) for e in range(3)]
                value, charges, trades = fresh[1]
                if value >= 88_000:
                    fresh_hits.append(year)
                rows["Annual"][*key,"fresh",year] = (START, charges, value, value-START,
                    fresh[0][0],fresh[2][0],int(value>=88000),trades)
                assert update(rule,r,year,Q(8)) == (8,0,0)
                rows["Eight"][*key,year] = (8,0)
                if rule in STOCK:
                    disputed = "article" if year == 2024 else next(
                        (t for t in basket(rule,year)[1] if t in {"CSC","FSLR","SBNY"}), "")
                    rows["Withhold"][*key,year] = (disputed, "" if disputed else value)
            detail = results[f"{rule}/{label}"] = {
                "savings":money(base[2020][1]), "final":money(base[2025][1]),
                "fresh_hits":fresh_hits, "carry_hits":carry_hits,
                "tickers":len({t for y in YEARS for t in basket(rule,y)[1]}),
                "closed":sum(v[3] for v in base.values()),
                "restoration_ceiling":ceiling(rule,r,base,1),
                "ceiling_low":ceiling(rule,r,lower,0)["monthly"],
                "ceiling_high":ceiling(rule,r,upper,2)["monthly"],
            }
            if rule in STOCK:
                for test, (excluded,final_balance) in hardest(rule,r,base).items():
                    rows["Omit"][*key,test] = (excluded,final_balance)
                    detail[test] = [excluded,money(final_balance)]
            for policy, floor in (("available",0),("surplus",START)):
                ledger, stats = reserve(rule,r,base[2020][1],floor)
                detail[policy] = stats
                for year,*figures in ledger:
                    rows["Bills"][*key,policy,year] = tuple(figures)
    return rows, results


SCHEMA = {
    "Annual": ("rule cost mode year", "open fees end gain low high hit roundtrips"),
    "Omit": ("rule cost test", "omitted end"),
    "Bills": ("rule cost policy year", "savings open paid count investable fees end"),
    "Hold": ("cost year", "opening_index_budget end"),
    "Eight": ("rule cost year", "end roundtrips"),
    "Withhold": ("rule cost year", "disputed end"),
}


def compare(expected):
    counts = {}
    errors = []
    for filename, records in expected.items():
        key, rest = (s.split() for s in SCHEMA[filename])
        observed = table(ROOT / (filename + ".csv"))
        assert len(observed) == len(records)
        seen, worst, cells = set(), Q(0), 0
        for row in observed:
            assert set(row) == set(key + rest), (filename, list(row))
            match = tuple(int(row[k]) if k == "year" else row[k] for k in key)
            assert match not in seen and match in records, match
            seen.add(match)
            for col,value in zip(rest,records[match],strict=True):
                if isinstance(value, str):
                    same = value == row[col]
                else:
                    diff = abs(value - Q(row[col]))
                    worst = max(worst,diff)
                    same = diff == 0 if isinstance(value,int) else diff < Q(1,100)
                if not same:
                    errors.append((filename,match,col,str(value),row[col]))
                cells += 1
        assert set(records) == seen
        counts[filename] = {"rows":len(seen), "fields_excluding_keys":cells,
                            "max_abs_difference":float(worst)}
    assert not errors, (len(errors), errors[:6])
    return counts


def main():
    assert sys.version_info[:2] == (3,12) and __debug__
    parser = argparse.ArgumentParser()
    parser.add_argument("--precheck",action="store_true")
    parser.add_argument("--write",action="store_true")
    args = parser.parse_args()
    check_guards()
    dates = ingest()
    expected, results = expected_outputs()
    if args.precheck:
        print(json.dumps(results,indent=2))
        return
    checks = compare(expected)
    report = {
        "checks": checks,
        "total_rows":sum(c["rows"] for c in checks.values()),
        "total_fields_excluding_keys":sum(c["fields_excluding_keys"] for c in checks.values()),
        "lead_supplied_new_dates":[2016,2023], "publication":dates,
        "old_missing_slots_unchanged":10, "named_positions":46, "results":results,
        "table_sha256": FILES, "review_sha256":sha(CHECK / "review.py"),
    }
    payload = json.dumps(report,indent=2,sort_keys=True) + "\n"
    if args.write:
        with (CHECK/"Match.json").open("x",encoding="utf-8",newline="\n") as f:
            f.write(payload)
    else:
        assert (CHECK/"Match.json").read_text(encoding="utf-8") == payload
    print(json.dumps(checks,indent=2))


if __name__ == "__main__":
    main()
