"""Offline replay for PIP-212 with sealed inputs, code and comparison ledgers."""
from collections import defaultdict
from datetime import UTC, date, datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import csv
import io
import json
import sys

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE))
from engine import (Bar, Case, NAMES, START, END, DAY, CAPITAL, PRINCIPAL, PERIOD, FEES,
                    days, review_dates, account, snapshot, signal, proceeds, require)
from capacity import bound

ARCHIVE = BASE.parent.parent / "three_places"
MODULES = ["engine.py", "capacity.py", "study.py", "test_rules.py", "Freeze.json"]
FROZEN = {
    "Plan.md": "3d6a0a04ef392f5822fa20694e91a1cec64c3874d8665f59faa433e62a98de56",
    "Interface.md": "30a41266bd574bef8b04ae1358c4e997efc585db27da25a5506e743d52fcc152",
    "../../three_places/Source.json": "ec0613849d7e144feb07d2ba2b755a21f737d2e7e0cc6462ba29ef45f2b6cea8",
    "../../three_places/Computed.json": "7b64909797b068d96a8b087e81ab186f299bc7e11333ce3da026eac7ee7f6b04",
}


def sha(path):
    return sha256(path.read_bytes()).hexdigest()


def timestamp():
    return datetime.now(UTC).isoformat(timespec="seconds")


def json_bytes(obj):
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode("utf8")


def csv_bytes(rows, fallback=None):
    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=list(rows[0]) if rows else fallback, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf8")


def persist(name, data, mode):
    path = BASE / name
    require(path.resolve() == path and path.parent == BASE, "unexpected output path")
    if mode in ("freeze", "run") and not path.exists():
        with path.open("xb") as stream:
            stream.write(data)
    require(path.read_bytes() == data, "different bytes in " + name)
    return sha256(data).hexdigest()


def check_files(directory, manifest):
    for name, digest in manifest.items():
        require(sha(directory / name) == digest, "changed input " + name)


def ticks(text):
    price = Decimal(text) * 100_000_000
    require(price.is_finite() and price > 0 and price == int(price), "bad price")
    return int(price)


def read_one(prices, support, calendar):
    quotes, proof = csv.reader(prices), csv.reader(support)
    require(next(quotes) == ["date", "open", "high", "low", "close"], "quote header")
    require(next(proof) == ["open_ms", "volume", "close_ms", "trades"], "support header")
    output = {}
    for d, (stamp, o, h, l, c), (op, volume, cl, count) in zip(calendar, quotes, proof, strict=True):
        require(stamp == str(d) and d not in output, "absent or duplicated date " + stamp)
        ms = (d - date(1970, 1, 1)).days * 86_400_000
        require(int(op) == ms and int(cl) == ms + 86_399_999 and
                Decimal(volume).is_finite() and Decimal(volume) > 0 and int(count) > 0,
                "invalid support row on " + stamp)
        bar = Bar(*map(ticks, (o, h, l, c)))
        require(bar.l <= min(bar.o, bar.c) <= max(bar.o, bar.c) <= bar.h, "bar range " + stamp)
        output[d] = bar
    return output


def source():
    freeze = json.loads((BASE / "Freeze.json").read_bytes())
    require(freeze["sha256"] == FROZEN, "protocol or input reference changed")
    check_files(BASE, FROZEN)
    src = json.loads((ARCHIVE / "Source.json").read_bytes())
    old = json.loads((ARCHIVE / "Computed.json").read_bytes())
    check_files(ARCHIVE, src["sources"])
    check_files(ARCHIVE, old)
    calendar = tuple(days(START, END))
    require(len(calendar) == 2_587 == src["calendar_days"], "date range")
    timeline = json.loads((ARCHIVE / "Requests.json").read_bytes())
    require([r["symbol"] for r in timeline] == [t + "USDT" for t in NAMES], "requested universe")
    segments = 0
    for request in timeline:
        require(request["timeZone"] == "UTC" and request["interval"] == "1d", "bad request scope")
        cursor = (START - date(1970, 1, 1)).days * 86_400_000
        for segment in request["parts"]:
            require(segment["startTime"] == cursor and segment["count"] == segment["limit"]
                    and 0 < segment["count"] <= 1000, "non-contiguous request")
            cursor += 86_400_000 * segment["count"]
            require(segment["endTime"] + 1 == cursor, "request end")
            segments += 1
        require(cursor == (END + DAY - date(1970, 1, 1)).days * 86_400_000, "bad final day")
    panel = {}
    for ticker in NAMES:
        with (ARCHIVE / "prices" / (ticker + ".csv")).open(encoding="utf8", newline="") as p, \
                (ARCHIVE / "support" / (ticker + ".csv")).open(encoding="utf8", newline="") as s:
            panel[ticker] = read_one(p, s, calendar)
    rows = sum(len(col) for col in panel.values())
    require(rows == src["price_rows"] == 31_044, "bar count")
    venue = json.loads((ARCHIVE / "Reference.json").read_bytes())["market"]
    limits = {v["symbol"]: v["notional"][0]["minNotional"] for v in venue}
    require(limits == src["minimum"], "minimum reference")
    eligible = sum(Decimal(m) <= Decimal("0.62") for m in limits.values())
    return panel, dict(rows=rows, dates=len(calendar), assets=list(NAMES), first=str(START), last=str(END),
                       sources=len(src["sources"]), controls=len(old), segments=segments, minimums=limits,
                       ticket_over_or_at_minimum=eligible, duplicate_rows=0, missing_rows=0,
                       reference_asof=[min(v["asof"] for v in venue), max(v["asof"] for v in venue)])


def previous_match(tables):
    """Compare every saved entry, exit and daily monetary field for the old controls."""
    spec = {
        "Daily": ("date positions cash settled equity", {}),
        "Sales": ("sequence ticker entry exit reason gross credit net cash realized elapsed costs fixed",
                  {"realized": "settled"}),
        "Declined": ("date ticker free settled required limit", {"free": "cash"}),
        "Decisions": ("date known_close positive top3 open_after", {"positive": "breadth", "open_after": "held"}),
    }
    matched = {}
    def old_control(row):
        return row["mode"] in ("Keep", "Hold", "Cash") and not row["excluded"]

    def project(rows, fields, mapping):
        return [tuple(str(row[mapping.get(f, f)]) for f in fields) for row in rows if old_control(row)]

    for name, (columns, mapping) in spec.items():
        alias = {"Decisions": "Reviews", "Declined": "Denials"}.get(name, name)
        fields = ("window cost mode " + columns).split()
        with (ARCHIVE / (name + ".csv")).open(encoding="utf8", newline="") as stream:
            prior = project(csv.DictReader(stream), fields, {})
        current = project(tables[alias], fields, mapping)
        require(prior == current, "historical control differs in " + name)
        matched[name] = dict(rows=len(prior), fields=fields)
    prior = json.loads((ARCHIVE / "Accounts.json").read_bytes())
    columns = "window cost mode sales wins gross fees net final rejected peak max_positions held_days lot_days".split()
    expected = project(prior, columns, {})
    require(expected == project(tables["Summary"], columns, {}) and len(expected) == 12, "control summaries")
    matched["Summary"] = dict(rows=len(expected), fields=columns)
    return matched


def selection(rows, steady, raw):
    left, right = (rows[case] for case in (steady, raw))
    common = left.keys() & right.keys()
    for item in common:
        require(all(left[item][k] == right[item][k] for k in ("exit", "reason", "gross", "credit", "net")),
                "same purchase different exit")
    first, other = left.keys() - common, right.keys() - common
    a = sum(left[item]["net"] for item in first)
    b = sum(right[item]["net"] for item in other)
    return dict(window=steady.window, cost=steady.cost, weekday=steady.weekday,
                common=len(common), common_net=sum(left[item]["net"] for item in common),
                steady_only=len(first), raw_only=len(other), steady_only_net=a, raw_only_net=b,
                advantage=a-b)


def analyze(tables):
    roster = {Case(*(r[f] for f in Case._fields)): r for r in tables["Summary"]}
    require(len(roster) == len(tables["Summary"]) == 116, "case count")
    sales = defaultdict(dict)
    for s in tables["Sales"]:
        case = Case(*(s[f] for f in Case._fields))
        identifier = (s["entry"], s["ticker"])
        require(identifier not in sales[case], "duplicate purchase in one account")
        sales[case][identifier] = s
    checks = []
    for w in PERIOD:
        ceiling = next(r["ceiling"] for r in tables["Capacity"] if r["window"] == w)
        for cost in FEES:
            main = roster[Case(w, cost, "Steady")]
            others = {m: roster[Case(w, cost, m)] for m in ("Cash", "Keep", "Hold", "Raw")}
            shifts = [roster[Case(w, cost, "Steady", d)] for d in range(1, 7)]
            excluded = {n: roster[Case(w, cost, "Steady", 0, n)] for n in NAMES}
            require(main["sales"] <= ceiling, "impossible sales count")
            for d in range(7):
                left = Case(w, cost, "Steady", d)
                right = Case(w, cost, "Raw", d)
                pair = selection(sales, left, right)
                require(pair["advantage"] == roster[left]["net"] - roster[right]["net"], "matching residual")
                tables["Selection"].append(pair)
            gaps = {m: main["net"] - row["net"] for m, row in others.items()}
            tests = dict(fully_priced=main["missing"] == 0 and main["open_lots"] == 0,
                         hundred_sales=main["sales"] >= 100,
                         ahead_of_cash=gaps["Cash"] > 0, ahead_of_keep=gaps["Keep"] > 0,
                         ahead_of_hold=gaps["Hold"] > 0, ahead_of_raw=gaps["Raw"] > 0,
                         without_top_sale=main["without_sale"] > 0,
                         without_top_name=main["without_asset"] > 0,
                         every_rerank=all(r["net"] > 0 for r in excluded.values()),
                         every_weekday=all(r["net"] > 0 for r in shifts))
            checks.append(dict(window=w, cost=cost, net=main["net"], final=main["final"], deltas=gaps,
                               sales=main["sales"], ceiling=ceiling, tests=tests, passed=all(tests.values()),
                               turnover_change_vs_keep=main["sales"]-others["Keep"]["sales"],
                               positive_shifts=sum(r["net"] > 0 for r in shifts),
                               shift_range=[min(r["net"] for r in shifts), max(r["net"] for r in shifts)],
                               positive_exclusions=sum(r["net"] > 0 for r in excluded.values()),
                               rerank_range=[min(r["net"] for r in excluded.values()),
                                             max(r["net"] for r in excluded.values())],
                               excluded_best_net=excluded[main["top_asset"]]["net"] if main["top_asset"] else None))
        base, stress = Case(w, "standard", "Steady"), Case(w, "stress", "Steady")
        bps, fixed = FEES["stress"]
        repriced = sum(proceeds(t["entry_ticks"], t["exit_ticks100"], bps)[1] - PRINCIPAL - 2*fixed
                       for t in sales[base].values())
        tables["CostEffect"].append(dict(window=w, standard_net=roster[base]["net"],
                                         stress_on_standard_buys=repriced,
                                         fee_effect=repriced-roster[base]["net"],
                                         admission_effect=roster[stress]["net"]-repriced,
                                         funded_stress=roster[stress]["net"],
                                         common_entries=len(sales[base].keys() & sales[stress].keys())))
    return dict(candidates=1, accounts=len(roster), passed=all(x["passed"] for x in checks), checks=checks)


def compute(panel):
    tables = defaultdict(list)
    main_closes = {}
    for w, (lo, hi) in PERIOD.items():
        schedules = {}
        main_closes[w] = set()
        for weekday in range(7):
            specs = [("Steady", ""), ("Raw", "")]
            if weekday == 0:
                specs.extend([("Keep", "")] + [("Steady", t) for t in NAMES])
            for mode, omitted in specs:
                schedules[mode, weekday, omitted] = {}
            for d in review_dates(lo, hi, weekday):
                info = snapshot(panel, d)
                for mode, omitted in specs:
                    schedules[mode, weekday, omitted][d] = signal(info, mode, omitted)
                if weekday == 0:
                    main_closes[w].update(days(d-58*DAY, d-2*DAY))
                    for name, values in info.items():
                        tables["Signals"].append(dict(window=w, review=str(d), ticker=name,
                                                      from_close=str(d-58*DAY), known_close=str(d-2*DAY), **values))
        summary, detail = bound(panel, w, schedules["Steady", 0, ""])
        tables["Capacity"].append(summary)
        tables["Opportunities"].extend(detail)
        for cost in FEES:
            for spec in [("Steady", 0, ""), ("Raw", 0, ""), ("Keep", 0, ""), ("Hold", 0, ""), ("Cash", 0, "")] + [
                    (m, k, "") for k in range(1, 7) for m in ("Steady", "Raw")] + [("Steady", 0, n) for n in NAMES]:
                case = Case(w, cost, *spec)
                result = account(panel, case, schedules.get(spec, {}))
                for name, rows in result.items():
                    tables[name].extend(rows)
    overlap = main_closes["early"] & main_closes["later"]
    warm = {d for d in main_closes["later"] if d < PERIOD["later"][0]}
    receipt = dict(monday_signal_days={w: len(dates) for w, dates in main_closes.items()},
                   reused_signal_days=sorted(map(str, overlap)), later_warmup_days=sorted(map(str, warm)),
                   controls=previous_match(tables), decision=analyze(tables))
    return tables, receipt


def main(mode):
    require(mode in ("inputs", "freeze", "run", "check") and sys.version_info[:2] == (3, 12)
            and sys.flags.isolated and sys.dont_write_bytecode and sys.flags.no_site, "use Python 3.12 -B -I -S")
    panel, meta = source()
    if mode == "inputs":
        print(json_bytes(meta).decode())
        return
    if mode == "freeze":
        receipt = dict(frozen_utc=timestamp(), sha256={f: sha(BASE / f) for f in MODULES}, panel=meta)
        print("Code seal", persist("Code.json", json_bytes(receipt), mode))
        return
    seal = json.loads((BASE / "Code.json").read_bytes())
    require(set(seal["sha256"]) == set(MODULES) and seal["panel"] == meta, "seal scope")
    check_files(BASE, seal["sha256"])
    tables, metrics = compute(panel)
    saved = {"Metrics.json": persist("Metrics.json", json_bytes(metrics), mode)}
    for name, rows in tables.items():
        fallback = (*Case._fields, "date", "ticker", "cash", "settled", "required", "limit") if name == "Denials" else None
        saved[name+".csv"] = persist(name+".csv", csv_bytes(rows, fallback), mode)
    seal = dict(code_sha256=sha(BASE / "Code.json"), files=saved,
                row_counts={name: len(rows) for name, rows in tables.items()})
    print("Output seal", persist("Results.json", json_bytes(seal), mode))
    print(json.dumps(metrics["decision"], indent=2))


if __name__ == "__main__":
    action = sys.argv[1]
    try:
        main(action)
    except Exception as err:
        if action == "run":
            receipt = dict(utc=timestamp(), error=type(err).__name__, message=str(err),
                           status="Scoring incomplete. Affected results unknown.")
            with (BASE / ("Failure-" + datetime.now(UTC).strftime("%Y%m%d%H%M%S%f") + ".json")).open("xb") as f:
                f.write(json_bytes(receipt))
        raise
