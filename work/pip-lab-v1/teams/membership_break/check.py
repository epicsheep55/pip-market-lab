"""PIP-292. Python 3.12 -I -S -B. Only network input is the pinned roster metadata."""
from pathlib import Path
import csv, hashlib, io, json, math, sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
LAB = ROOT.parents[1]
OLD = ROOT.parent / "company_only"
URL = "https://raw.githubusercontent.com/fja05680/sp500/master/S%26P%20500%20Ticker%20Intervals.csv"
SHA = "d07aeb03c410cf039c2e08ed640a467bbb39488a0cc916a31b9865d3aa6f6aff"
FILES, OUTPUTS = {}, {}


def pin(path, expected=None):
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert path.resolve() == path and path.is_relative_to(LAB)
    assert not expected or digest == expected, path
    FILES[path.relative_to(LAB).as_posix()] = digest
    return digest


def record(name, obj):
    path = ROOT / name
    if name.endswith(".json"):
        body = (json.dumps(obj, sort_keys=True, allow_nan=False, indent=2) + "\n").encode("ascii")
    else:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(obj[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(obj)
        body = buffer.getvalue().encode("ascii")
    if not path.exists():
        with path.open("xb") as fp:
            fp.write(body)
    assert path.read_bytes() == body, "Different output. Preserve and diagnose."
    OUTPUTS[name] = hashlib.sha256(body).hexdigest()


def inputs():
    assert sys.version_info[:2] == (3, 12) and __debug__
    pin(ROOT / "Plan.md", "ebd26c5ed1ed5aa81b3db91a0880f7d8d116876e005899daa7b2762b14444f64")
    pin(Path(__file__).resolve())
    pin(OLD / "Seal.json", "fde1cee11edc1ed7d48fbee469f9ddd446cd2dc1ef120923c80bdf7785e390c5")
    for filename, check in json.loads((OLD / "Seal.json").read_bytes())["files"].items():
        pin(LAB / filename, check)
    pin(OLD / "results/Accounts.csv", "497db13ab76b0cdadd340747f395c107e9fbfd7b1133314ee81b551c94ea4127")
    pin(OLD / "results/Signals.csv", "452107c270438f74732416234a5a7b32144f30d5ff2da3f2ec46ee49a2286985")
    with urlopen(URL, timeout=25) as response:
        assert response.url == URL and response.status == 200
        body = response.read(54261)
    assert len(body) == 54260 and hashlib.sha256(body).hexdigest() == SHA
    rows = list(csv.DictReader(io.StringIO(body.decode("utf-8-sig"))))
    assert len(rows) == 1421
    return rows


def roster(rows, day):
    tickers = [r["ticker"].replace(".", "-") for r in rows
               if r["start_date"] <= day and (not r["end_date"] or day < r["end_date"])]
    assert len(set(tickers)) == len(tickers)
    return set(tickers)


def ranking(source, names, periods, rows):
    checks = {int(r["year"]):r for r in source.readcsv(OLD/"results/Signals.csv") if r["group"] == "all"}
    output, top, schedule, original = [], [], {}, {}
    for i in range(13, len(periods), 12):
        entry = periods[i][0][0]
        year = int(entry[:4])
        history = [periods[i-13][-1]] + [q for block in periods[i-12:i] for q in block]
        begin, start = history[0]
        end, finish = history[-1]
        active = roster(rows, end)
        returns = {s:finish[s]/start[s]-1 for s in names
                   if all(s in p and math.isfinite(p[s]) and p[s] > 0 for _,p in history)}
        ranked = sorted(returns, key=lambda s:(-returns[s], s))
        selected = [s for s in ranked if s in active]
        known = checks[year]
        assert (begin, end, entry, len(history), len(ranked), ranked[:5]) == (
            known["begin"], known["signal"], known["effective"], int(known["sessions"]),
            int(known["eligible"]), known["top"].split("+"))
        assert len(selected) >= 5 and end < entry and int(end[:4])+1 == year
        assert sorted(set(names) - set(ranked)) == list(filter(None,known["excluded"].split("+")))
        a, b = ranked[:5], selected[:5]
        schedule[year] = dict.fromkeys(b, 0.2)
        original[year] = dict.fromkeys(a, 0.2)
        output.append(dict(year=year, first=begin, signal=end, entry=entry, sessions=len(history),
                           eligible=len(ranked), roster=len(active), matched=len(selected),
                           unmatched=len(active)-len(selected), dropped_from_eligible="+".join(sorted(set(ranked)-active)),
                           original="+".join(a), filtered="+".join(b),
                           lost="+".join(sorted(set(a)-set(b))), gained="+".join(sorted(set(b)-set(a))),
                           fifth_pct=100*returns[a[-1]], filtered_fifth_pct=100*returns[b[-1]]))
        for s in dict.fromkeys(a+b):
            top.append(dict(signal=end, entry=entry, ticker=s, adjusted_pct=100*returns[s],
                            original_rank=ranked.index(s)+1, filtered_rank=selected.index(s)+1 if s in selected else ""))
    assert len(output) == 11 and sum(r["roster"] for r in output) == 5546
    assert sum(r["matched"] for r in output) == 1323
    return output, top, schedule, original


def accounts(source, spans, schedule, original):
    reference = {(r["strategy"], r["cost"], r["start"], int(r["months"])):r
                 for r in source.readcsv(OLD/"results/Accounts.csv")}
    results, monthly, holdings, small, summary = [], [], [], [], []
    for rule in ("drift", "resize"):
        for level in ("standard", "stress"):
            subset = []
            for start, duration in source.INDICES:
                check, _, _ = source.run(spans, rule, original, level, start, duration)
                row, ledger, lots = source.run(spans, rule, schedule, level, start, duration)
                key = (level, row["start"], duration)
                prior = reference[rule, *key]
                for field in ("cash", "fees", "turnover", "drawdown", "sales", "buys", "closures", "loss_months", "goal_months"):
                    assert abs(check[field]-float(prior[field])) < 1e-5
                assert len(lots) == row["closures"] and abs(sum(lot["net"] for lot in lots) - row["net"]) < 1e-5
                row.update(original_cash=check["cash"], change_vs_original=row["cash"]-check["cash"],
                           qqq=float(reference["qqq", *key]["cash"]), idle=float(reference["cash", *key]["cash"]))
                assert row["idle"] == 40000
                if duration == 126:
                    monthly.extend(ledger)
                    holdings.extend(lots)
                results.append(row)
                subset.append(row)
            mini,_,_ = source.run(spans, rule, schedule, level, 0, 126, capital=8.)
            assert mini["cash"] == 8 and mini["buys"] == mini["sales"] == 0
            small.append(mini)
            for window, target in ((12,88000), (16,104000)):
                rows = [r for r in subset if r["months"] == window]
                assert len(rows) == 127-window
                summary.append(dict(rule=rule,cost=level,months=window,windows=len(rows),target=target,
                                    hits=sum(r["cash"]>=target for r in rows),
                                    original_hits=sum(r["original_cash"]>=target for r in rows),
                                    january_count=sum(r["start"].endswith("-01") for r in rows),
                                    january_hits=sum(r["cash"]>=target and r["start"].endswith("-01") for r in rows),
                                    first_cash=rows[0]["cash"], worst_cash=min(r["cash"] for r in rows),
                                    best_cash=max(r["cash"] for r in rows), losses=sum(r["cash"]<40000 for r in rows)))
    assert len(results) == 920 and len(monthly) == 504
    return results, monthly, holdings, small, summary


def main():
    rows = inputs()
    sys.path.insert(0, str(OLD))
    import study
    names, spans, meta = study.history()
    assert len(names) == 128
    signals, top, schedule, original = ranking(study, names, spans, rows)
    results, monthly, holdings, small, summary = accounts(study, spans, schedule, original)
    for name, data in (("Signals",signals),("Leaders",top),("Accounts",results),("Months",monthly),
                       ("Positions",holdings),("Small",small),("Windows",summary)):
        record(name+".csv", data)
    record("Receipt.json", dict(research_date_utc="2026-12-29", python=sys.version.split()[0], price_history=meta,
                                files=FILES, metadata_url=URL, metadata_sha256=SHA, intervals=len(rows),
                                baseline_reproduced=len(results), reconstructed_matches=sum(r["matched"] for r in signals),
                                original_signals=len(signals), outcomes="No outside prices or wider portfolio simulated",
                                outputs=OUTPUTS))
    print("Verified", len(results), "baseline replays and corresponding filtered cases.")


if __name__ == "__main__":
    main()
