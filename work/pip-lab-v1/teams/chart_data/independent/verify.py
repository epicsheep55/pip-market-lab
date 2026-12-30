"""Read-only PIP-242 reconciliation. Use Python 3.12 -B -I -S, without a network."""
from collections import Counter, defaultdict
from copy import deepcopy
from decimal import Decimal as D, ROUND_HALF_UP, getcontext
from hashlib import sha256
from pathlib import Path
from typing import NamedTuple
import csv
import gzip
import io
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
PINS = HERE / "SourceHashes.json"
SEAL = "1692dbc5d3862cbe8e6c2cd19ea154196a94456b99ec716237fbf8e5f67df9e2"
START = D(40000)
USD = D("1e-7")
RATIO = D("1e-12")
getcontext().prec = 75

# Explicit selection independent of the proposed export, in its agreed display order.
INCLUDE = {
    254: "adaptive equal matched spy qqq ai mix trend relative cash",
    256: "leader blend two exclude spy qqq fixed_ai ai_growth cash",
    241: "blend spy qqq fixed_ai core_growth index_trend ai_growth sectors_us "
         "world_rotation multi_stability defensive_companies spy_year half_spy cash",
    257: "wide eight wide_no_nvda named first_pair spy qqq cash",
    266: "adaptive fixed hold half stocks bonds balanced spy qqq cash",
    251: "split keep protect hold mix spy cash",
    240: "mix timed spy cash",
}
PAIRS = {
    254: ("teams/adaptive_cross", "teams/adaptive_cross/independent"),
    256: ("adaptive_panel", "teams/adaptive_panel_review"),
    241: ("multi_asset/results", "teams/allocation_verifier/scored"),
    257: ("teams/company_universe/results", "teams/company_universe/independent"),
    266: ("teams/global_rotation", "teams/global_rotation/independent"),
    251: ("teams/growth_reserve", "teams/growth_reserve/independent"),
    240: ("teams/one_portfolio", "teams/one_portfolio/independent"),
}
EQUITY = {241, 256, 257, 266}
METRICS = Counter()
MAX_CHANGE = defaultdict(int)


def verify(test, where):
    if not test:
        raise ValueError(where)


def close(a, b, field, where, eps=USD):
    delta = abs(D(a) - D(b))
    verify(delta <= eps, f"{where} {field}: {a} differs from {b}")
    MAX_CHANGE[field] = max(MAX_CHANGE[field], delta)


def months(study):
    year = 2017 if study == 256 else (2016 if study in EQUITY else 2020)
    return [f"{n // 12}-{n % 12 + 1:02d}" for n in range(12 * year, 12 * 2026 + 6)]


def unique(pairs):
    result = {}
    for name, value in pairs:
        verify(name not in result, f"duplicate key {name}")
        result[name] = value
    return result


def invalid_constant(s):
    raise ValueError(f"invalid number {s}")


def decode(data):
    return json.loads(data, parse_float=D, object_pairs_hook=unique, parse_constant=invalid_constant)


class Evidence:
    def __init__(self):
        raw = PINS.read_bytes()
        verify(sha256(raw).hexdigest() == SEAL, "unrecognized input list")
        self.hashes = decode(raw)
        self.used = set()

    def read(self, key):
        expected = self.hashes[key]
        content = (LAB / key).read_bytes()
        verify(sha256(content).hexdigest() == expected, f"changed source {key}")
        self.used.add(key)
        return content

    def obj(self, key):
        return decode(self.read(key))

    def rows(self, key):
        with io.StringIO(self.read(key).decode("utf-8-sig"), newline="") as h:
            yield from csv.DictReader(h, strict=True)

    def check_receipts(self):
        # Check source-specific coverage and the published links between runs.
        a, b = PAIRS[254]
        run, copy = self.obj(a+"/Run.json"), self.obj(b+"/Reconstruction.json")
        match = self.obj(b+"/Agreement.json")
        verify(not run["missing_required_marks"] and not run["withheld"] and
               not run["rejected_buys"] and not copy["failed"] and
               not copy["refusals"] and not match["first_differences"], "254 missing")
        for name in ("Accounts.csv", "Months.csv"):
            verify(match["lead"][name] == run["files"][name]["sha256"] == self.hashes[a+"/"+name]
                   and match["independent"][name] == self.hashes[b+"/"+name], "254 links")

        a, b = PAIRS[256]
        result, checked = self.obj(a+"/Result.json"), self.obj(b+"/Evidence.json")
        agreement = self.obj(a+"/Agreement.json")
        verify(not agreement["mismatches"] and agreement["matched"]["Months"] == 9576 and
               agreement["reference"] == self.hashes[b+"/Evidence.json"] and
               agreement["result"] == self.hashes[a+"/Result.json"], "256 agreement")
        for name in ("Accounts.csv", "Months.csv"):
            verify(result["digests"][name] == self.hashes[a+"/"+name] and
                   checked["files"][name]["sha256"] == self.hashes[b+"/"+name], "256 links")
        common = self.obj("multi_asset/Source.json")
        verifier = self.obj("teams/allocation_verifier/Seal.json")
        panel = self.obj(b+"/Lock.json")
        verify(common["sessions"] == 2902 and panel["sources"]["multi_asset/Adjusted.csv"] ==
               common["daily_sha256"] == verifier["input_sha256"], "241/256 coverage")
        a, b = PAIRS[241]
        agreement = self.obj("multi_asset/Checked.json")
        verify(not agreement["unequal"] and agreement["counts"]["Months"]["records"] == 12096,
               "241 agreement")
        for name in ("Accounts", "Months"):
            verify(agreement["files"][name] == {"primary": self.hashes[f"{a}/{name}.csv"],
                   "independent": self.hashes[f"{b}/{name}.csv"]}, "241 links")

        a, b = PAIRS[257]
        result, copy = self.obj(a+"/Evidence.json"), self.obj(b+"/Rebuilt.json")
        match = self.obj(b+"/Match.json")
        verify(result["unpriced_selected"] == copy["missing_holdings"] == 0 and
               len(copy["coverage"]["gaps"]) == 4 and match["pip257"]["mismatches"] == 0,
               "257 selected holdings or coverage")
        for name in ("Accounts", "Months"):
            verify(result["csv_sha256"][name] == self.hashes[f"{a}/{name}.csv"] and
                   copy["outputs"][name] == self.hashes[f"{b}/{name}.csv"], "257 links")

        a, b = PAIRS[266]
        copy, match = self.obj(b+"/Independent.json"), self.obj(b+"/Match.json")
        verify(copy["data"]["unpriced"] == 0 and match["independent"] == self.hashes[b+"/Independent.json"]
               and copy["model"] == self.hashes[b+"/Model.json.gz"], "266 independent controls")
        for name in ("Accounts", "Months"):
            verify(match["files"][name] == self.hashes[f"{a}/{name}.csv"], "266 links")

        a, b = PAIRS[240]
        receipt = self.obj(a+"/Release.json")
        verify(receipt["evidence"]["unpriced_sales"] == receipt["evidence"]["discrepancies"] == 0,
               "240 coverage")
        for name in ("Summary.csv", "Daily.csv", "Months.csv", "independent/Checks.csv",
                     "independent/Daily.csv", "independent/Months.csv"):
            verify(receipt["files"][name] == self.hashes[a+"/"+name], "240 links")

        a, b = PAIRS[251]
        self.reserve = self.obj(b+"/Independent.json")
        agreement = self.obj(b+"/Reconciled.json")
        verify(agreement["independent"] == self.hashes[b+"/Independent.json"] and
               self.reserve["refusals"] == 0 and self.reserve["dates"] == 2373, "251 links")
        for name, table, rows in (("runs", "Runs", 980), ("monthly", "Monthly", 13440)):
            proof = agreement[name]
            verify(proof["lead_hash"] == self.hashes[f"{a}/{table}.csv"] and
                   proof["differences"] == 0 and proof["seen"] == rows and
                   proof["count"] == rows * len(proof["compared"]), "251 agreement")
        verify(all(D(x) == 0 for x in agreement["monthly"]["maxima"].values()),
               "251 monthly agreement")


class PathCheck(NamedTuple):
    wealth: tuple
    fees: D
    closures: int
    drop: D
    buys: int
    sales: int
    losses: int
    hits: int


def selected(study, records):
    for row in records:
        if study in EQUITY:
            if (row["cost"], row["mode"]) != ("standard", "retain"):
                continue
            if "start" in row and (row["start"], row["end"]) != (months(study)[0], "2026-06"):
                continue
            key = row["strategy"]
        else:
            if (row["cost"], row["span"]) != ("Base", "Long"):
                continue
            if study != 251 and row["mode"] != "Keep":
                continue
            key = {"Gate": "timed", "Index": "spy"}.get(row["policy"], row["policy"].lower())
        if key in INCLUDE[study].split():
            yield key, row


def indexed(study, records):
    return unique(selected(study, records))


def ledgers(ev, study, review):
    folder = PAIRS[study][review] + "/"
    daily = {}
    if study == 266 and review:
        model = decode(gzip.decompress(ev.read(folder + "Model.json.gz")))
        balances, accounts = model["Months"], model["Accounts"]
    elif study == 251 and review:
        # Archived row agreement is complete, but there is no second monthly ledger file.
        return {}, {}, {}
    else:
        month_file, account_file = "Months.csv", "Accounts.csv"
        if study == 251:
            month_file, account_file = "Monthly.csv", "Runs.csv"
        if study == 240:
            account_file = "Checks.csv" if review else "Summary.csv"
            daily = indexed(study, ev.rows(folder + "Daily.csv"))
        balances, accounts = ev.rows(folder + month_file), ev.rows(folder + account_file)
    grouped = defaultdict(list)
    for key, row in selected(study, balances):
        grouped[key].append(row)
    return grouped, indexed(study, accounts), daily


def check_one(study, key, ledger, review):
    grouped, accounts, days = ledger
    rows, account = grouped[key], accounts[key]
    where = f"PIP-{study}/{key}/{'review' if review else 'lead'}"
    verify([r["month"] for r in rows] == months(study), where + " dates")
    verify(D(account["paid"]) == 0, where + " paid")
    equity = study in EQUITY
    previous = peak = START
    fees = max_dd = dd = D(0)
    closures = buys = sales = hits = losses = 0
    wealth = []
    for i, r in enumerate(rows, 1):
        m = where + "/" + r["month"]
        end, gain = (D(r[k]) for k in (("closing", "net") if equity else ("economic", "change")))
        verify(D(r["paid"]) == 0 and end > 0 and D(r["fees"]) >= 0, m + " paid/invalid")
        close(gain, end - previous, "change", m)
        verify((gain < 0) == (end < previous) and (gain >= 4000) == (end - previous >= 4000),
               m + " gain classification")
        losses += gain < 0
        hits += gain >= 4000
        peak = max(peak, end)
        max_dd = max(max_dd, 1 - end / peak)
        if equity:
            close(r["opening"], previous, "opening", m)
            verify(D(r["daily_min"]) - USD <= end <= D(r["daily_max"]) + USD, m + " bounds")
            verify(max(dd, max_dd) <= D(r["drawdown"]) + RATIO, m + " drop")
            dd = D(r["drawdown"])
            fees += D(r["fees"])
            # The standard stock engine charges $1 plus 5 bp on each executed side.
            close(r["fees"], D(r["turnover"]) * D(".0005") + int(r["buys"]) + int(r["sales"]),
                  "fee formula", m)
        else:
            verify(D(r["liquid"]) == end and fees <= D(r["fees"]), m + " liquidation/fees")
            fees = D(r["fees"])
            if study == 251:
                verify(int(r["blocked"]) == 0, m + " blocked")
                close(end, sum(D(r[k]) for k in ("growth", "locked", "invested", "unlocked")),
                      "reserve", m)
                # Every quarterly sale clears a whole position. Core exits once at the end.
                expected_sales = (3 * (i == 78) if key == "hold" else
                                  3 * (i // 3) + int(key == "split" and i == 78))
                verify(int(r["sales"]) == expected_sales, m + " full sales")
                sales = closures = expected_sales
                buys = int(r["buys"])
            else:
                verify(int(r["refused"]) == 0 and D(r["due"]) == 0, m + " refused/due")
                basis = D(r["basis" if study == 254 else "open_cost"])
                close(D(r["cash"]) + basis, START + D(r["realized"]), "basis", m)
        if study != 251:
            verify(0 <= int(r["closures"]) <= int(r["sales"]), m + " closures")
            buys += int(r["buys"])
            sales += int(r["sales"])
            closures += int(r["closures"])
        wealth.append(end)
        previous = end
    if equity:
        close(dd, account["drawdown"], "fraction", where, RATIO)
        verify(hits == int(account["goal_months"]) and losses == int(account["loss_months"]),
               where + " gain/loss counts")
        verify(len(rows) == int(account["months"]), where + " account length")
    else:
        close(rows[-1]["realized"], previous - START, "liquidation", where)
        if study == 240:
            daily = days[key]
            verify(int(daily["days"]) == 2373 and len(rows) == 78, where + " days")
            if not review:
                verify(int(daily["month_ends"]) == 78, where + " daily ledger month count")
            close(daily["economic"], previous, "daily end", where)
            close(daily["monthly_drawdown"], max_dd, "fraction", where, RATIO)
            close(account["drawdown"], max_dd, "fraction", where, RATIO)
            dd = D(daily["drawdown"])
        elif study == 254:
            verify(int(account["daily_marks" if review else "days"]) == 2373, where + " days")
            dd = D(account["max_drawdown"])
        else:
            dd = D(account["drawdown"])
    verify(max_dd <= dd + RATIO and dd <= 1, where + " daily maximum")
    if not (study == 240 and review):
        verify((buys, sales) == (int(account["buys"]), int(account["sales"])), where + " activity")
    verify(closures == int(account["sales" if study == 251 else "closures"]), where + " completed exits")
    close(account["final" if study == 251 else "cash"], previous, "terminal cash", where)
    close(account["fees"], fees, "total fees", where)
    if "net" in account:
        close(account["net"], previous - START, "total gain", where)
    return PathCheck(tuple(wealth), D(account["fees"]), closures, dd, buys, sales, losses, hits)

def check_sources():
    ev = Evidence()
    ev.check_receipts()
    expected = {}
    for study in INCLUDE:
        primary, replica = (ledgers(ev, study, copy) for copy in (False, True))
        for key in INCLUDE[study].split():
            where = f"{study}/{key}"
            if study == 251 and key in {"mix", "spy", "cash"}:
                continue
            direct = check_one(study, key, primary, False)
            if study == 251:
                proof = ev.reserve["studies"][f"Long/{key.title()}/Base"]
                for prop, reference in (("economic", direct.wealth[-1]), ("fees", direct.fees),
                                        ("months_12", direct.wealth[11]), ("months_16", direct.wealth[15]),
                                        ("worst", min(y - x for x, y in
                                                   zip((START,) + direct.wealth, direct.wealth)))):
                    close(proof[prop], reference, "reserve reproduction", where)
                close(proof["drawdown"], direct.drop, "fraction", where, RATIO)
                verify((proof["sales"], proof["negative"], proof["winners4000"]) ==
                       (direct.closures, direct.losses, direct.hits), where + " reserve controls")
                METRICS["archived_agreement_months"] += len(direct.wealth)
            else:
                other = check_one(study, key, replica, True)
                verify(direct.closures == other.closures and direct.buys == other.buys and direct.sales == other.sales and
                       direct.hits == other.hits and direct.losses == other.losses, where + " counts")
                close(direct.fees, other.fees, "replica fees", where)
                close(direct.drop, other.drop, "replica fraction", where, RATIO)
                for date, left, right in zip(months(study), direct.wealth, other.wealth, strict=True):
                    close(left, right, "replica wealth", where + "/" + date)
                METRICS["paired_ledger_months"] += len(direct.wealth)
            expected[study, key] = direct
    verify(ev.used == set(ev.hashes), "unused source receipt")
    # Controls repeated in the reserve page are deliberately borrowed from PIP-240.
    for key in ("mix", "spy", "cash"):
        expected[251, key] = expected[240, key]
        METRICS["borrowed_months"] += len(months(251))
    # These controls share precisely the same dates and should yield the same curves.
    pairs = [((240, k), (254, k)) for k in ("mix", "spy", "cash")]
    pairs += [((241, k), (dest, k)) for dest in (257, 266) for k in ("cash", "spy", "qqq")]
    pairs.append(((241, "fixed_ai"), (257, "named")))
    for a, b in pairs:
        l, r = expected[a], expected[b]
        for x, y in zip(l.wealth, r.wealth, strict=True):
            close(x, y, "shared control", str((a,b)))
        verify(l.closures == r.closures, "shared control closures")
        close(l.fees, r.fees, "shared control fees", str((a,b)))
        close(l.drop, r.drop, "shared control fraction", str((a,b)), RATIO)
    METRICS["shared_control_pairs"] = len(pairs)
    return expected


def numeric(val, ref, where):
    verify(type(val) in (D, int) and D(val).is_finite() and D(val) == D(ref), where)


def cents(value):
    return D(str(value)).quantize(D(".01"), rounding=ROUND_HALF_UP)


def summary_check(verified):
    """Compare browser-like binary arithmetic with original decimal amounts before display."""
    main = {}
    for (study, key), path in verified.items():
        label = f"{study}/{key}"
        values = (START,) + path.wealth
        annual_start = 0
        for i in range(1, len(values)):
            verify(cents(values[i]) == cents(float(values[i])), label + " cents")
            verify(cents(values[i] - values[i-1]) == cents(float(values[i]) - float(values[i-1])),
                   label + " month gain")
            if i % 12 == 0 or i == len(path.wealth):
                verify(cents(values[i] - values[annual_start]) ==
                       cents(float(values[i]) - float(values[annual_start])), label + " calendar gain")
                annual_start = i
        avg = (values[-1] - START) / len(path.wealth)
        verify(cents(avg) == cents((float(values[-1]) - 40000) / len(path.wealth)), label + " average")
        verify(cents(path.drop * 100) == cents(float(path.drop) * 100) and
               cents(path.fees) == cents(float(path.fees)), label + " drop / fees")
        if key == INCLUDE[study].split()[0]:
            main[study] = {"key": key, "end": str(cents(values[-1])), "fees": str(cents(path.fees)),
                           "daily_drop_percent": str(cents(path.drop * 100)), "closures": path.closures,
                           "loss_months": path.losses, "gain_at_least_4000": path.hits}
    return main


def panel_test(proposed, expected):
    studies = proposed["studies"]
    verify(len(studies) == len(INCLUDE) and {s["id"] for s in studies} == set(INCLUDE), "study set")
    for study in studies:
        n = study["id"]
        verify(type(n) is int and study["initial"] == START and study["dates"] == months(n),
               f"{n} budget/calendar")
        verify(all(type(study[f]) is str and study[f].strip() for f in ("label", "note")), f"{n} context")
        series = study["series"]
        verify([s["key"] for s in series] == INCLUDE[n].split(), f"{n} comparisons/order")
        verify(len(set(s["label"] for s in series)) == len(series), f"{n} ambiguous labels")
        for entry in series:
            key = entry["key"]
            label = f"{n}/{key}"
            path = expected[n, key]
            owner = 240 if n == 251 and key in ("cash", "mix", "spy") else n
            verify(type(entry.get("source_id", n)) is int and entry.get("source_id", n) == owner,
                   label + " source")
            verify(type(entry["label"]) is str and entry["label"].strip(), label + " empty title")
            verify(type(entry["closures"]) is int and entry["closures"] == path.closures, label + " closures")
            numeric(entry["fees"], path.fees, label + " fees")
            numeric(entry["drop"], path.drop, label + " drop")
            verify(type(entry["values"]) is list and len(entry["values"]) == len(study["dates"]),
                   label + " length")
            previous = float(START)
            losses = hits = 0
            for date, amount, source in zip(study["dates"], entry["values"], path.wealth, strict=True):
                numeric(amount, source, label + "/" + date)
                gain = float(amount) - previous
                previous = float(amount)
                losses += gain < 0
                hits += gain >= 4000
            verify((losses,hits) == (path.losses,path.hits), label + " browser precision or gain classes")


def challenge(proposed, expected):
    def probe(name, change, study=254):
        copy = deepcopy(proposed)
        item = next(s for s in copy["studies"] if s["id"] == study)
        change(item, item["series"][0])
        try:
            panel_test(copy, expected)
        except (ValueError, KeyError, TypeError):
            METRICS["mutations_rejected"] += 1
        else:
            raise ValueError("accepted " + name)
    probe("wrong budget", lambda s, x: s.update(initial=80000))
    probe("partial month", lambda s, x: s["dates"].__setitem__(-1, "2026-07"))
    probe("duplicate month", lambda s, x: s["dates"].__setitem__(1, s["dates"][0]))
    probe("missing price", lambda s, x: x["values"].__setitem__(4, None))
    probe("carried price", lambda s, x: x["values"].__setitem__(4, x["values"][3]))
    probe("rounded balance", lambda s, x: x["values"].__setitem__(3, round(x["values"][3], 2)))
    probe("float as string", lambda s, x: x["values"].__setitem__(3, str(x["values"][3])))
    probe("substituted payout", lambda s, x: x["values"].__setitem__(-1, 40000))
    probe("wrong fee convention", lambda s, x: x.update(fees=x["fees"] + 1), 241)
    probe("counting sales", lambda s, x: x.update(closures=177))
    probe("monthly risk", lambda s, x: x.update(drop=D(".3204")), 240)
    probe("missing series", lambda s, x: s["series"].pop(), 257)
    probe("zero final", lambda s, x: x["values"].__setitem__(-1, 0), 266)
    probe("mixed years", lambda s, x: x["values"].pop(12), 256)
    probe("unrecognized reserve sale", lambda s, x: x.update(closures=78), 251)
    probe("missing control source", lambda s, x: s["series"][-1].pop("source_id"), 251)
    probe("unrecognized source", lambda s, x: x.update(source_id=240), 254)
    probe("sub-cent drift", lambda s, x: x["values"].__setitem__(1, x["values"][1] + D("1e-18")))


def main():
    verify(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site
           and sys.dont_write_bytecode, "use Python 3.12 -B -I -S")
    verify(sys.argv[1:] in ([], ["--sources"]), "unexpected arguments")
    expected = check_sources()
    report = {"sources": SEAL, "portfolios": len(expected),
              "months": sum(len(t.wealth) for t in expected.values())}
    if not sys.argv[1:]:
        raw = (HERE.parent / "Panel.json").read_bytes()
        proposed = decode(raw)
        panel_test(proposed, expected)
        challenge(proposed, expected)
        report["panel"] = sha256(raw).hexdigest()
        report["primary_checks"] = summary_check(expected)
    else:
        report["panel"] = "unexamined"
    report["checks"] = dict(METRICS)
    report["max_absolute_differences"] = {k: str(v) for k,v in MAX_CHANGE.items()}
    print(json.dumps(report, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()

