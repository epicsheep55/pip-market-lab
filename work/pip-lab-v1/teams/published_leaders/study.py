"""Reprice the frozen December articles offline. Python 3.12, standard library."""
import csv
import hashlib
import io
import itertools
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal as D, getcontext
from pathlib import Path
from statistics import median
from urllib.parse import urlsplit

getcontext().prec = 40
BASE = Path(__file__).resolve().parent
PERIODS = {"early": range(2015, 2018), "middle": range(2018, 2021), "recent": range(2021, 2025)}
YEARS = range(2016, 2026)
RATES = {"standard": D(".0005"), "higher": D(".002")}
START, TARGET = D(40000), D(48000)
FIELDS = "year cost priced cash index basket without_best omitted goal low high".split()
METRICS = "span_begin elapsed open annual_gain annual_average cumulative_average fees hit known needed".split()
SOURCE_HASH = {
    "../company_price_source/Slots.csv": "89cb682198b7642c1a1252ce9135011a24d943119d77d8d679e3cee02d2c275f",
    "../company_price_source/PublicChecks.csv": "5fae8f0f33417de55156ac0fcb1f180929a76af61ed7759127eb9258c1bd67ca",
    "Index.csv": "28068f6ec40ea0a44c765c7f5d380c30976b70c00898bdf712cc6d88c9a8ba52",
}
# The published lists are unchanged. Membership objections apply only to a
# separate bound on the strength of the evidence. See Checks.md.
CHALLENGES = {2017: "CSC", 2018: "FSLR"}


def require(condition, note):
    if not condition:
        raise ValueError(str(note))


def digest(path):
    return hashlib.sha256((BASE / path).read_bytes()).hexdigest()


def read_csv(path):
    with (BASE / path).open(encoding="utf-8-sig", newline="") as f:
        result = list(csv.DictReader(f))
    require(result and all(None not in r and None not in r.values() for r in result), path)
    return result


def read_json(path):
    return json.loads((BASE / path).read_text(encoding="utf-8-sig"))


def input_value(s):
    n = D(s)
    require(n.is_finite(), f"Nonfinite value {s}")
    return n


def to_csv(rows, columns=None):
    out = io.StringIO(newline="")
    writer = csv.DictWriter(out, fieldnames=columns or list(rows[0]), lineterminator="\n")
    writer.writeheader()
    for r in rows:
        writer.writerow({k: f"{x:.6f}" if isinstance(x, D) else x for k, x in r.items()})
    return out.getvalue().encode("utf-8")


def to_json(record):
    return (json.dumps(record, indent=2, ensure_ascii=False,
                       default=lambda d: f"{d:.6f}", sort_keys=True) + "\n").encode("utf-8")


def url_ok(url):
    parts = urlsplit(url)
    return bool(parts.scheme in ("http", "https") and parts.hostname)


def validate_date(year, published, as_of, entry):
    p = date.fromisoformat(published)
    require(date(year, 12, 1) <= p <= date(year, 12, 29) and p < date.fromisoformat(entry),
            f"Unusable publication {published}")
    if as_of:
        require(date(year, 12, 1) <= date.fromisoformat(as_of) <= p, f"Timing defect {as_of}")


def measures(raw):
    """Point, low, high. Annual percentages or a pair of printed wealth levels."""
    tag = raw["method"]
    if tag == "missing":
        require(not any(raw[k] for k in ("start", "end", "percent", "precision")), raw)
        return None
    require(url_ok(raw["source"]) and raw["ticker"], raw)
    h = input_value(raw["precision"]) / 2
    require(h > 0, raw)
    if tag == "annual":
        require(not raw["start"] and not raw["end"], raw)
        z = 1 + input_value(raw["percent"]) / 100
        bottom, top = z - h / 100, z + h / 100
    else:
        require(tag in {"ratio", "graph"} and not raw["percent"], raw)
        a, b = input_value(raw["start"]), input_value(raw["end"])
        require(min(a, b) > h, raw)
        z, bottom, top = b / a, (b - h) / (a + h), (b + h) / (a - h)
    require(0 < bottom <= z <= top, raw)
    return z, bottom, top


def ordered(path, signals):
    rows = read_csv(path)
    require([(int(r["signal_year"]), int(r["rank"])) for r in rows] ==
            list(itertools.product(signals, range(1, 6))), f"Unmatched slot or duplicate in {path}")
    return rows


def calendar():
    for name, expected in SOURCE_HASH.items():
        require(digest(name) == expected, f"Input changed {name}")
    reference = read_csv("../company_price_source/Slots.csv")
    market = {int(row["year"]): row for row in read_csv("Index.csv")}
    require(list(market) == list(YEARS), "Calendar changed")
    old = {}
    for yr, record in market.items():
        members = [r for r in reference if int(r["selection"]) == yr]
        require(len(members) == 5, yr)
        old[yr] = {r["ticker"] for r in members}
        require(len(old[yr]) == 5, yr)
        require(all((r["signal_end"], r["end"]) == (record["start"], record["end"])
                    for r in members), f"Last December close disagrees {yr}")
        require(url_ok(record["source"]) and input_value(record["precision"]) > 0, yr)
        record["multiple"] = 1 + input_value(record["percent"]) / 100
    return market, old


def crosscheck(y, ticker, marks, comparison):
    if not marks or (y, ticker) not in comparison:
        return {}
    ref = comparison[y, ticker]
    est, low, high = [(k - 1) * 100 for k in marks]
    gap_external = max(D(0), low - D(ref["source_upper"]), D(ref["source_lower"]) - high)
    gap_local = max(D(0), low - D(ref["archive_pct"]), D(ref["archive_pct"]) - high)
    require(max(gap_local, gap_external) <= D(".25"),
            f"Withhold unexplained material discrepancy {ticker} {y}")
    return dict(previous_external=ref["external_pct"], previous_local=ref["archive_pct"],
                difference_pp=est - D(ref["external_pct"]), excess_gap_pp=max(gap_local, gap_external))


def load_data():
    freeze = read_json("Freeze.json")
    require(freeze["plan"].lower() == digest("Plan.md"), "Study lock")
    registered = datetime.fromisoformat(freeze["utc"])
    require(registered.utcoffset() == timedelta(0), "UTC required")
    market, old = calendar()
    comparison = {(int(r["year"]), r["ticker"]): r
                  for r in read_csv("../company_price_source/PublicChecks.csv")}
    bank = read_json("Bank.json")
    rows, rosters = [], {y: [] for y in YEARS}
    for folder, signals in PERIODS.items():
        lock = read_json(folder + "/SelectionLock.json")
        stamp = datetime.fromisoformat(lock["utc"])
        require(stamp.utcoffset() == timedelta(0) and stamp >= registered, "Selection chronology")
        require(lock["sha256"].lower() == digest(folder + "/Selections.csv"), "Selection changed")
        picks = ordered(folder + "/Selections.csv", signals)
        returns = ordered(folder + "/Outcomes.csv", signals)
        for s, r in zip(picks, returns, strict=True):
            year = int(s["signal_year"]) + 1
            ticker = s["ticker"]
            require(ticker == r["ticker"], f"Position changed {year} {ticker}")
            entry, exit_date = market[year]["start"], market[year]["end"]
            if ticker:
                require(ticker == ticker.upper() and s["issuer"] and s["basis"]
                        and s["search_pass"] in ("1", "2", "3", "4") and url_ok(s["url"]), s)
                validate_date(year - 1, s["published"], s["as_of"], entry)
            else:
                require(r["method"] == "missing" and not s["url"] and s["note"], s)
            marks = measures(r)
            if year == 2022 and ticker == "SBNY" and marks:
                require(marks[1] <= 1 + D(bank["low_pct"]) / 100 <=
                        1 + D(bank["high_pct"]) / 100 <= marks[2], "Bank interval")
            rosters[year].append((ticker, marks))
            prev = crosscheck(year, ticker, marks, comparison)
            if prev:
                ref = comparison[year, ticker]
                require(ref["start"] == entry and ref["end"] == exit_date, "Mismatched dates")
            point, bottom, top = [(m - 1) * 100 for m in marks] if marks else [None] * 3
            rows.append(dict(
                year=year, signal_year=year - 1, rank=s["rank"], ticker=ticker, issuer=s["issuer"],
                published=s["published"], as_of=s["as_of"], entry=entry, exit=exit_date,
                search_pass=s["search_pass"], method=r["method"], pct=point, low_pct=bottom,
                high_pct=top, also_previous=int(ticker in old[year]) if ticker else None,
                membership_challenged=int(CHALLENGES.get(year) == ticker) if ticker else None,
                previous_external=prev.get("previous_external"), previous_local=prev.get("previous_local"),
                difference_pp=prev.get("difference_pp"), excess_gap_pp=prev.get("excess_gap_pp"),
                article=s["url"], outcome=r["source"], block=folder))
    for y, positions in rosters.items():
        listed = [t for t, _ in positions if t]
        refs = {(row["article"], row["published"], row["search_pass"], row["as_of"])
                for row in rows if row["year"] == y}
        require(len(listed) in (0, 5) and len(set(listed)) == len(listed) and len(refs) == 1,
                f"Mixed list {y}")
    return rows, rosters, {y: record["multiple"] for y, record in market.items()}


def settle(budget, mark, rate):
    """Gross buy, entry fee, liquidation mark, exit fee, net proceeds."""
    ticket = (budget - 1) / (1 + rate)
    if ticket < 25:
        return D(0), D(0), D(0), D(0), budget
    entry_fee = D(1) + rate * ticket
    value = ticket * mark
    exit_fee = D(1) + rate * value
    require(abs(ticket + entry_fee - budget) < D("1e-22") and value >= exit_fee, "Funding")
    return ticket, entry_fee, value, exit_fee, value - exit_fee


def portfolio(values, positions, index, rate):
    best = min(positions, key=lambda item: (-item[1][0], item[0]))[0]
    result = dict(omitted=best, fees=D(0), open=values["basket"])
    result["index"] = settle(values["index"], index, rate)[-1]
    for name, side in (("basket", 0), ("low", 1), ("high", 2), ("without_best", 0)):
        budget = values[name] / 5
        final = D(0)
        for t, marks in positions:
            if name == "without_best" and t == best:
                final += budget
            else:
                buy, charge, gross, fee, net = settle(budget, marks[side], rate)
                require(buy >= 25, "Unexpectedly unfunded purchase")
                final += net
                if name == "basket":
                    result["fees"] += charge + fee
        result[name] = final
    require(result["low"] <= result["basket"] <= result["high"], "Rounding stress")
    return result


def compute(rosters, market, cost):
    rate = RATES[cost]
    fresh, continuing, lots = [], [], []
    base = {k: START for k in ("index", "basket", "low", "high", "without_best")}
    balance, length = base, 0
    for year, positions in rosters.items():
        require(len(positions) == 5, "No reduced denominator")
        count = sum(m is not None for _, m in positions)
        known = D(0)
        for rank, (symbol, marks) in enumerate(positions, start=1):
            buy, charge, gross, fee, net = settle(START / 5, marks[0] if marks else D(1), rate)
            if marks:
                known += net
            lots.append(dict(year=year, cost=cost, rank=rank, ticker=symbol, reserved=START / 5,
                             invested=buy if symbol else None, entry_fee=charge if symbol else None,
                             gross=gross if marks else None, exit_fee=fee if marks else None,
                             net=net if marks else None, gain=net - START / 5 if marks else None))
        line = dict(year=year, cost=cost, priced=count, cash=START)
        if count != 5:
            fresh.append(dict(**line, index=settle(START, market[year], rate)[-1], goal=START + TARGET,
                              known=known, needed=max(D(0), START + TARGET - known)))
            continuing.append(line)
            balance, length = base, 0
            continue
        length += 1
        for output, wallet, elapsed in ((fresh, base, 1), (continuing, balance, length)):
            outcome = portfolio(wallet, positions, market[year], rate)
            end, change = outcome["basket"], outcome["basket"] - wallet["basket"]
            goal = START + TARGET * elapsed
            outcome.update(line, span_begin=year - elapsed + 1, elapsed=elapsed, goal=goal,
                           annual_gain=change, annual_average=change / 12,
                           cumulative_average=(end - START) / (12 * elapsed), hit=int(end >= goal))
            if output is fresh:
                require(known == end, "Lot reconciliation")
            else:
                balance = outcome
            output.append(outcome)
    return fresh, continuing, lots


def pair_bounds(fresh, withhold=()):
    """Exhaust missing binary outcomes, without assigning a dollar value to a gap."""
    values = [None if row["year"] in withhold or "basket" not in row else
              bool(row["hit"]) for row in fresh]
    measured = list(itertools.pairwise(values))
    unknown = values.count(None)
    possibilities = []
    for guesses in itertools.product([False, True], repeat=unknown):
        replacements = iter(guesses)
        scenario = [next(replacements) if v is None else v for v in values]
        possibilities.append(sum(a and b for a, b in itertools.pairwise(scenario)))
    misses = [row.get("high", D("Infinity")) < START + TARGET and
              row["year"] not in withhold for row in fresh]
    return dict(full_pairs=sum(None not in pair for pair in measured),
                hit_pairs=sum(a is True and b is True for a, b in measured),
                missing_years=unknown, max_pairs_if_all_gaps_hit=max(possibilities),
                pairs_ruled_out_even_with_favorable_rounding=sum(a or b for a, b in itertools.pairwise(misses)))


def summary(fresh, continuing, lots):
    complete = [row for row in fresh if row["priced"] == 5]
    runs = {}
    for row in continuing:
        if "span_begin" in row:
            runs[row["span_begin"]] = row
    return dict(
        years_priced=len(complete),
        year_gaps=[row["year"] for row in fresh if row["priced"] < 5],
        completed_positions=sum(row["net"] is not None for row in lots),
        losing_positions=sum(row["gain"] is not None and row["gain"] < 0 for row in lots),
        losing_years=[row["year"] for row in complete if row["basket"] < START],
        beat_index=[row["year"] for row in complete if row["basket"] > row["index"]],
        after_omission_beat_index=[row["year"] for row in complete if row["without_best"] > row["index"]],
        hits=[row["year"] for row in complete if row["hit"]],
        higher_bound_hits=[row["year"] for row in complete if row["high"] >= row["goal"]],
        median=median(row["basket"] for row in complete) if complete else None,
        strongest=max(complete, key=lambda r: r["basket"], default=None),
        weakest=min(complete, key=lambda r: r["basket"], default=None),
        contiguous_period_ends=list(runs.values()),
        fresh_pairs=pair_bounds(fresh), membership_challenged_pairs=pair_bounds(fresh, CHALLENGES),
        continuing_annual_gains_at_least_48000=[r["year"] for r in continuing
                                               if r.get("annual_gain", 0) >= TARGET],
        cumulative_pace_reached=[r["year"] for r in continuing if r.get("hit")],
        eight_dollar_openings=0)


def artificial():
    # The two years where Dec 29 itself was the market close must reject that day's articles.
    for year, stamp, as_of, entry in [
        (2017, "2017-12-29", "", "2017-12-29"), (2023, "2023-12-29", "", "2023-12-29"),
        (2015, "2015-12-30", "", "2015-12-31"), (2022, "2022-12-28", "2022-12-29", "2022-12-30"),
        (2018, "2018-12-22", "2018-11-30", "2018-12-31"),
    ]:
        try:
            validate_date(year, stamp, as_of, entry)
        except ValueError:
            pass
        else:
            raise ValueError("Too late or stale")
    validate_date(2017, "2017-12-28", "2017-12-26", "2017-12-29")
    flat = [(s, (D(1),) * 3) for s in "EDBCA"]
    high = [(s, (D(3),) * 3) for s in "EDBCA"]
    missing = high[:4] + [("A", None)]
    trial = {2016: high, 2017: missing, 2018: high, 2019: high, 2020: flat}
    for cost, rate in RATES.items():
        f, c, lots = compute(trial, {key: D(1) for key in trial}, cost)
        require(f[2]["omitted"] == "A" and f[2]["basket"] == c[2]["basket"], "Gap or tie")
        require(c[3]["elapsed"] == 2 and "basket" not in f[1] and "index" not in c[1], "Gap")
        require(f[1]["priced"] == 4 and f[1]["known"] == sum(r["net"] for r in lots[5:9]), "Partial")
        require(abs(f[4]["basket"] - ((START - 5) * (1 - rate) / (1 + rate) - 5)) < D("1e-22"),
                "Fee algebra")
        require(settle(D(8) / 5, D(3), rate)[-1] * 5 == D(8), "Minimum")
        require(pair_bounds(f)["hit_pairs"] == 1 and pair_bounds(f)["max_pairs_if_all_gaps_hit"] == 3,
                "Adjacent success")
        require(c[4]["goal"] == D(184000), "Cumulative target")
    return "Synthetic dates, holes, fees, tie, minimum, adjacent successes and compounding passed."


def run():
    test_result = artificial()
    register, rosters, benchmark = load_data()
    outputs = {"Register.csv": to_csv(register)}
    totals = dict(
        method_counts=dict(Counter(r["method"] for r in register)),
        list_count=sum(bool(row["ticker"]) for row in register if row["rank"] == "1"),
        unique_tickers=len({row["ticker"] for row in register if row["ticker"]}),
        overlap=sum(row["also_previous"] or 0 for row in register),
        source_comparisons=sum(row["previous_external"] is not None for row in register),
        synthetic_checks=test_result, real_orders=0, observed_monthly_cash=None,
    )
    fresh, carry, holdings = [], [], []
    for cost in RATES:
        f, c, lots = compute(rosters, benchmark, cost)
        fresh.extend(f)
        carry.extend(c)
        holdings.extend(lots)
        totals[cost] = summary(f, c, lots)
    outputs.update({"Fresh.csv": to_csv(fresh, FIELDS + METRICS),
                    "Carry.csv": to_csv(carry, FIELDS + METRICS),
                    "Positions.csv": to_csv(holdings), "Summary.json": to_json(totals)})
    sources = [*SOURCE_HASH, "Freeze.json", "Plan.md", "Checks.md", "Format.md",
               "Bank.json", "bank.py", "Signature.md", "study.py"]
    sources.extend(folder + "/" + filename for folder in PERIODS
                   for filename in ("Selections.csv", "SelectionLock.json", "Outcomes.csv"))
    outputs["Receipt.json"] = to_json(dict(
        input_sha256={name: digest(name) for name in sources},
        output_sha256={name: hashlib.sha256(content).hexdigest() for name, content in outputs.items()},
        python="3.12", dates="US close to close", calculations="40 significant digits, 6 shown"))
    for name, content in outputs.items():
        path = BASE / name
        if path.exists():
            require(path.read_bytes() == content, f"Preserve original, inspect difference in {name}")
    for name, content in outputs.items():
        path = BASE / name
        if not path.exists():
            with path.open("xb") as out:
                out.write(content)
    print(test_result)
    print("Reconciled 50 original slots, 10 annual calendars and two charges.")


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Use Python 3.12")
    if sys.argv[1:] == ["--test"]:
        print(artificial())
    else:
        run()
