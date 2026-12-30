"""PIP-297. Aggregate-only local source audit, Python 3.12 -B -I -S."""
import csv
import hashlib
import importlib.util
import io
import json
import math
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parent
LAB = HOME.parents[1]
STUDY = HOME.parent / "company_only"
INPUT = STUDY / "results"
FREEZE = "799ad2dc015d93dec4f2f4aef6078aacab74ce769d2374cb30673ca85d35f36f"
FILES = {}


def ensure(check, why):
    if not check:
        raise ValueError(why)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fixed(path, wanted=None):
    path = path.resolve()
    ensure(path.is_relative_to(LAB), "source path")
    key = path.relative_to(LAB).as_posix()
    FILES[key] = digest(path)
    ensure(wanted is None or wanted == FILES[key], f"changed {key}")
    return path


def rows(path):
    with fixed(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def record(filename, data):
    path = HOME / filename
    ensure(path.resolve().parent == HOME, "output path")
    if filename.endswith(".csv"):
        out = io.StringIO()
        writer = csv.DictWriter(out, fieldnames=list(data[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
        payload = out.getvalue().encode("utf8")
    else:
        payload = (json.dumps(data, sort_keys=True, allow_nan=False, indent=2) + "\n").encode()
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(payload)
    ensure(path.read_bytes() == payload, "changed output " + filename)
    return digest(path)


def pinned():
    ensure(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site and
           sys.flags.dont_write_bytecode and not sys.flags.optimize, "use Python 3.12 -B -I -S")
    fixed(HOME / "audit.py")
    freeze = json.loads(fixed(HOME / "Freeze.json", FREEZE).read_bytes())
    for file, expected in freeze["files"].items():
        fixed(HOME / file, expected)
    for file, expected in json.loads((STUDY / "Seal.json").read_bytes())["files"].items():
        fixed(LAB / file, expected)
    for file, expected in json.loads((INPUT / "Evidence.json").read_bytes())["csv_sha256"].items():
        fixed(INPUT / (file + ".csv"), expected)
    spec = importlib.util.spec_from_file_location("reader", STUDY / "study.py")
    reader = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reader)
    names, spans, archive = reader.history()
    panels = {d: p for m in spans for d, p in m}
    dates = list(panels)
    ensure(dates == sorted(dates) and dates[0] == "2014-12-31" and dates[-1] == "2026-06-30", "calendar")
    ensure(len(names) == 128 and len(panels) == 2890, "scope")
    return set(names), panels, archive


def score(names, panels):
    signals = [x for x in rows(INPUT / "Signals.csv") if x["group"] == "all"]
    dates = list(panels)
    years = {y: [d for d in dates if int(d[:4]) == y] for y in range(2014, 2027)}
    slots, thresholds, screened, events, annuals, selections = [], [], set(), [], {}, {}
    def pct(symbol, a, b):
        return 100 * (panels[b][symbol] / panels[a][symbol] - 1)
    for reference in signals:
        y = int(reference["year"])
        start, cutoff, end = [years[yr][-1] for yr in (y-2, y-1, y)]
        prior = [start] + years[y-1]
        forward = [cutoff] + years[y]
        eligible = [s for s in names if all(s in panels[d] for d in prior)]
        order = sorted(eligible, key=lambda s: (-pct(s, start, cutoff), s))
        selected = order[:5]
        selections[y] = selected
        ensure(len(prior) == int(reference["sessions"]) and len(order) == int(reference["eligible"])
               and selected == reference["top"].split("+") and cutoff == reference["signal"]
               and start == reference["begin"] and years[y][0] == reference["effective"], "rank mismatch")
        thresholds.append(dict(selection=y, eligible=len(order), fifth=order[4],
                               fifth_pct=pct(order[4], start, cutoff), sixth=order[5],
                               sixth_pct=pct(order[5], start, cutoff),
                               gap_pp=pct(order[4], start, cutoff) - pct(order[5], start, cutoff)))
        for i, s in enumerate(selected, 1):
            ensure(all(s in panels[d] for d in forward), "missing selected forward")
            fresh, delayed = years[y][0], years[y][3]
            slots.append(dict(selection=y, rank=i, ticker=s, signal_start=start, signal_end=cutoff,
                              prior_pct=pct(s, start, cutoff), end=end, forward_pct=pct(s, cutoff, end),
                              fresh=fresh, fresh_gross_pct=pct(s, fresh, end),
                              fourth=delayed, fourth_gross_pct=pct(s, delayed, end),
                              was_held=s in selections.get(y-1, [])))
            for yr, block in ((y-1, prior), (y, forward)):
                key = s, yr
                if key in annuals:
                    continue
                annuals[key] = pct(s, block[0], block[-1])
                for a, b in zip(block, block[1:]):
                    ensure((s, b) not in screened, "duplicate daily screen")
                    screened.add((s, b))
                    change = pct(s, a, b)
                    if abs(change) >= 25:
                        events.append(dict(ticker=s, previous=a, date=b, change_pct=change,
                                           selected_prior=yr+1 in range(2016, 2027) and
                                           s in signals[yr-2015]["top"].split("+"),
                                           selected_forward=s in selections.get(yr, [])))
    ensure(len(slots) == 55 and len(thresholds) == 11, "slot count")
    outliers = [dict(ticker=s, year=y, change_pct=v) for (s,y),v in sorted(annuals.items())
                if y < 2026 and (v > 100 or v < -40)]
    outputs = {"Slots.csv": slots, "Boundary.csv": thresholds, "LargeYears.csv": outliers,
               "Events.csv": sorted(events, key=lambda x: (x["date"], x["ticker"]))}
    return selections, outputs, dict(slots=len(slots), unique_symbol_periods=len(annuals),
                                    distinct_issuers=len(set(s for s,y in annuals)),
                                    daily_intervals=len(screened), absolute_25pct_or_more=len(events),
                                    outlier_full_years=len(outliers))


def bridge(panels, picks):
    # Work directly in dollars. Apply growth to held dollars on the next close.
    # Reproduce the entire annual path without reusing PIP-287 portfolio code.
    exposures, summaries, closed, stress, outgoing = [], [], [], [], []
    accounts = rows(INPUT / "Accounts.csv")
    holdings = rows(INPUT / "Holdings.csv")
    challenges = rows(INPUT / "ChallengeLots.csv")
    months = rows(INPUT / "Months.csv")
    short = rows(INPUT / "ChallengeMonths.csv")
    allerrors = []
    def match(actual, expected):
        error = abs(actual - float(expected))
        ensure(error < 1.e-5, f"reconciliation {actual} vs {expected}")
        allerrors.append(error)
    for mode, fee in (("standard", .0005), ("stress", .002)):
        for start in ("2016-01", "2025-03", "2026-01"):
            ledger = {}
            receipts = {}
            purchases = {}
            entry = {}
            cash = 40000.
            prev = None
            names = {}
            review = months if start == "2016-01" else short if start == "2025-03" else []
            closes = {r["month"]: r["closing"] for r in review if r["strategy"] == "drift" and
                      r["cost"] == mode and r.get("start", start) == start}
            modekey = dict(start=start, cost=mode)
            base = 40000.
            for d, panel in panels.items():
                if d[:7] < start:
                    continue
                y = int(d[:4])
                reset = prev is None or prev[:4] != d[:4]
                if reset:
                    k = 0
                    names = picks[y]
                    liquid = cash + sum(ledger.values()) * (1-fee) - len(ledger)
                    sale_amount = {s: amt if s not in names else amt - (cash + sum(ledger.values()))/5
                                   for s, amt in ledger.items()
                                   if s not in names or amt - (cash + sum(ledger.values()))/5 >= 25}
                    if y == 2026:
                        base = liquid
                        ensure(not set(names).intersection(ledger), "overlap in 2026")
                else:
                    k += 1
                growth = {s: panel[s]/panels[prev][s] for s in ledger}
                for s in ledger:
                    ledger[s] *= growth[s]
                if k == 0:
                    for s, amt in sale_amount.items():
                        gross = amt * growth[s]
                        net = gross * (1-fee) - 1
                        receipts[s] += net
                        cash += net
                        if y == 2026:
                            outgoing.append(dict(**modekey, ticker=s, date=d,
                                                 previous_net=amt*(1-fee)-1, net=net,
                                                 change=net - (amt*(1-fee)-1)))
                        if s not in names:
                            closed.append(dict(**modekey, ticker=s, entered=entry.pop(s), exited=d,
                                               net=receipts.pop(s)-purchases.pop(s)))
                            del ledger[s]
                        else:
                            ledger[s] -= gross
                    if y == 2026:
                        funding = cash
                    if not sale_amount:
                        demand = {s: (cash + sum(ledger.values())) / 5 - ledger.get(s, 0)
                                  for s in names}
                if k == 2 and sale_amount:
                    demand = {s: (cash + sum(ledger.values())) / 5 - ledger.get(s, 0) for s in names}
                if k == (3 if sale_amount else 0):
                    use = {s: v for s, v in demand.items() if v >= 25}
                    scale = min(1., max(0., cash-len(use))/((1+fee)*sum(use.values()))) if use else 0
                    for s, need in use.items():
                        gross = need * scale
                        ensure(gross > 0, "unfunded")
                        paid = gross*(1+fee)+1
                        cash -= paid
                        ledger[s] = ledger.get(s, 0) + gross
                        purchases[s] = purchases.get(s, 0) + paid
                        entry.setdefault(s, d)
                        receipts.setdefault(s, 0.)
                    ensure(cash > -1.e-6, "overdraft")
                    if y == 2026:
                        ensure(abs(cash) < 1.e-6, "unspent in 2026")
                if d[:7] in closes:
                    if prev and prev[:7] != d[:7]:
                        match(previous_close, closes[prev[:7]])
                previous_close = cash + sum(ledger.values())*(1-fee) - len(ledger)
                prev = d
            if closes:
                match(previous_close, closes["2026-06"])
            ending = cash
            individual = {}
            for s in names:
                received = ledger[s]*(1-fee) - 1
                ending += received
                spent = purchases[s]
                profit = received - spent
                individual[s] = profit
                ensure(entry[s] == ("2026-01-02" if start == "2026-01" else "2026-01-07"), "entry date")
                exposures.append(dict(**modekey, ticker=s, entered=entry[s], exited=d,
                                      spent=spent, received=received, profit=profit,
                                      exit_weight_pct=ledger[s]*100/sum(ledger.values())))
                closed.append(dict(**modekey, ticker=s, entered=entry[s], exited=d, net=profit))
            ensure(d == "2026-06-30", "end")
            target = next(r for r in accounts if r["strategy"] == "drift" and r["cost"] == mode
                          and r["start"] == start and r["end"] == "2026-06" and
                          int(r["months"]) == {"2016-01":126, "2025-03":16, "2026-01":6}[start])
            match(ending, target["cash"])
            match(ending - base, funding - base + sum(individual.values()))
            chips = individual["MU"] + individual["INTC"]
            summaries.append(dict(**modekey, december_or_cash=base, after_jan2_sales=funding,
                                  outgoing_change=funding-base, incoming_net=sum(individual.values()),
                                  final_cash=ending, six_month_gain=ending-base,
                                  gain_from_start=ending-40000, chips_net=chips,
                                  chips_of_six_month_net_pct=100*chips/(ending-base),
                                  chips_of_whole_net_pct=100*chips/(ending-40000),
                                  chips_terminal_weight_pct=100*(ledger["MU"]+ledger["INTC"])/sum(ledger.values())))
            if start == "2025-03":
                for affected in (names, ["MU","INTC"], ["MU"], ["INTC"]):
                    sensitivity = sum(ledger[s] for s in affected) * (1-fee)
                    stress.append(dict(**modekey, names="+".join(affected), baseline=ending,
                                       headroom=ending-104000, break_even_drop_pct=100*(ending-104000)/sensitivity,
                                       down_2pct=ending-.02*sensitivity, down_3pct=ending-.03*sensitivity))
            if start != "2026-01":
                known = holdings if start == "2016-01" else challenges
                existing = {(r["ticker"], r["entered"], r["exited"]): r["net"] for r in known
                            if r.get("start", start) == start and r["strategy"] == "drift" and r["cost"] == mode}
                ours = {(r["ticker"], r["entered"], r["exited"]): r["net"] for r in closed
                        if r["start"] == start and r["cost"] == mode}
                ensure(existing.keys() == ours.keys(), "holding dates")
                for key in ours:
                    match(ours[key], existing[key])
    return {"Bridge.csv": summaries, "Holdings2026.csv": exposures, "Outgoing.csv": outgoing,
            "Threshold.csv": stress, "Closed.csv": closed}, dict(checked_dollars=len(allerrors),
            max_dollar_error=max(allerrors), matched_paths=len(summaries))


def main():
    names, panels, archive = pinned()
    selections, outputs, summary = score(names, panels)
    capital, reconciliation = bridge(panels, selections)
    outputs.update(capital)
    hashes = {name: record(name, data) for name, data in outputs.items()}
    info = dict(summary=summary, archive=archive, comparisons=reconciliation, inputs=FILES, outputs=hashes)
    print(record("Audit.json", info), summary, reconciliation)


if __name__ == "__main__":
    main()
