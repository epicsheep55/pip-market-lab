"""Read-only reconciliation of sealed runs, plus dollar tables for the PIP-221 report."""
import csv
import hashlib
import io
import json
import statistics
import sys
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UNIT = 1_000_000
BASE = 40_000 * UNIT
PAY = 4_000 * UNIT
CASES = ("keep", "pay", "hold", "draw")


def digest(path):
    return hashlib.sha256((ROOT / path).read_bytes()).hexdigest()


def rows(path):
    with (ROOT / path).open(encoding="ascii", newline="") as f:
        return list(csv.DictReader(f, strict=True))


def read(path):
    return json.loads((ROOT / path).read_bytes())


def dollars(value):
    return format(Decimal(value) / UNIT, ".6f")


def make_csv(records):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=records[0], lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return stream.getvalue().encode("ascii")


def compare():
    seals = {}
    for receipt in ("Results", "DrawResults", "CountResults", "HighResults",
                    "ResolveResults", "PairResults", "Compiled", "Figures", "ApprovedFigures"):
        path = receipt + ".json"
        seals[path] = digest(path)
        report = read(path)
        if receipt == "CountResults":
            targets = {"Count.csv": report["summary"], "Intervals.csv": report["intervals"]}
        else:
            targets = report.get("files", report.get("outputs"))
        for target, expected in targets.items():
            assert digest(target) == expected, target
    for svg, chart in read("VisualCheck.json").items():
        assert not chart["outside"] and not chart["overlaps"]
        assert digest(svg) == chart["hash"] and digest(svg.replace(".svg", ".png")) == chart["png"]
    seals["VisualCheck.json"] = digest("VisualCheck.json")
    for filename in ("Match.json", "SupplementCheck.json", "checkpoints/Match.json", "ReleaseCheck.json", "Review.md"):
        name = "independent/" + filename
        seals[name] = digest(name)
    assert read("independent/Match.json")["compared_fields"] == 406420
    assert read("independent/SupplementCheck.json")["draw"]["identical_fields"] == 41130
    matches = {}
    for folder, names in (
        ("", ("Accounts", "Months", "Sales")),
        ("draw/", ("DrawAccounts", "DrawMonths", "DrawSales")),
        ("count/", ("Count",)),
        ("checkpoints/", ("Checkpoints", "Ceilings")),
        ("example/", ("Example", "LimitsByMonth")),
        ("pair/", ("Pair", "Schedule", "SaleLimits")),
    ):
        for name in names:
            filename = name + ".csv"
            replica = "independent/" + folder + ("Starts" if name == "Ceilings" else name) + ".csv"
            assert digest(filename) == digest(replica), filename
            matches[filename] = {"replica": replica, "rows": len(rows(filename)), "sha256": digest(filename)}
    exact, replica = "Exact.csv", "independent/checkpoints/Exact.csv"
    first = (ROOT / exact).read_bytes().splitlines()
    second = (ROOT / replica).read_bytes().splitlines()
    assert first[0] == b"period,month,numerator,denominator"
    assert second[0] == b"period,month,combined_gain_n,combined_gain_d"
    assert len(first) == 1031 and first[1:] == second[1:]
    failure = digest("verify_release_first.py")
    assert failure == "8de7c74fe4445151039e34640232e5f9bd0689044ad76244bd973cb2ebdcef66"
    return {"receipts": seals, "identical": matches, "different_headers": {
        "initial_reader": failure, "original_stop": "AssertionError: Exact.csv",
        "lead_sha256": digest(exact), "checker_sha256": digest(replica), "identical_data_rows": 1030,
        "correction": "Assert the independent headers separately and match every data line in order."}}


def campaign():
    account = {}
    month = {}
    for prefix in ("", "Draw"):
        for r in rows(prefix + "Accounts.csv"):
            key = (r["period"], r["bp"], r.get("case", "draw"))
            assert key not in account
            account[key] = r
            month[key] = []
        for r in rows(prefix + "Months.csv"):
            month[r["period"], r["bp"], r.get("case", "draw")].append(r)
    assert len(account) == 900 and sum(map(len, month.values())) == 12360
    for key, r in account.items():
        settled = BASE
        history = month[key]
        assert len(history) == int(r["months"])
        for m in history:
            settled += int(m["net"]) - int(m["paid"])
            assert settled == int(m["settled"]) and 0 <= int(m["paid"]) <= PAY
            if int(m["paid"]):
                assert settled >= BASE
                if key[2] == "draw":
                    assert int(m["marked"]) >= BASE
        assert int(r["gross"]) - int(r["cost"]) == int(r["net"])
        assert sum(int(m["paid"]) for m in history) == int(r["paid"])
        assert settled == int(r["end_cash"]) == int(history[-1]["marked"])
        assert settled + int(r["paid"]) == BASE + int(r["net"])
        if key[2] in CASES:
            assert not int(r["excess"]) and not int(r["denied"])
    return account, month


def continuation(month):
    monthly, segments = [], []
    for bp in ("20", "50"):
        for case in CASES:
            history = month["full", bp, case]
            assert len(history) == 83
            for m in history:
                monthly.append(dict(bp_per_side=bp, case=case, month=m["month"],
                    sales_or_slices=int(m.get("sales", m.get("legs"))),
                    **{k + "_usd": dollars(int(m[k])) for k in ("net", "paid", "free", "settled", "marked")}))
            for label, start, end in (("first_12", 0, 12), ("next_60", 12, 72),
                    ("2026_through_November", 72, 83), ("first_16", 0, 16),
                    ("after_first_12", 12, 83), ("all", 0, 83)):
                segment = history[start:end]
                net, paid = ([int(m[k]) for m in segment] for k in ("net", "paid"))
                initial = int(history[start-1]["settled"]) if start else BASE
                marked = int(history[start-1]["marked"]) if start else BASE
                close = int(segment[-1]["settled"])
                mark = int(segment[-1]["marked"])
                assert initial + sum(net) - sum(paid) == close
                segments.append(dict(bp_per_side=bp, case=case, span=label, first=segment[0]["month"],
                    last=segment[-1]["month"], months=len(segment), initial_settled_usd=dollars(initial),
                    net_usd=dollars(sum(net)), net_per_month_usd=dollars(Decimal(sum(net))/len(segment)),
                    lost_months=sum(n < 0 for n in net), months_net_4000=sum(n >= PAY for n in net),
                    lowest_month=segment[net.index(min(net))]["month"], lowest_net_usd=dollars(min(net)),
                    full_payments=paid.count(PAY), paid_usd=dollars(sum(paid)),
                    end_settled_usd=dollars(close), end_marked_usd=dollars(mark),
                    mark_change_plus_paid_usd=dollars(mark-marked+sum(paid))))
    return monthly, segments


def fresh(account):
    starts = [f"{yr}-{mo:02}" for yr in range(2020, 2026) for mo in range(1, 13)]
    ceilings = {r["period"]: r for r in rows("Ceilings.csv") if r["period"] in starts}
    assert set(ceilings) == set(starts)
    certificates = {r["period"]: int(r["k"]) for r in reversed(rows("Checkpoints.csv"))
                    if r["period"] in starts and int(r["deficit"])}
    assert Counter(certificates.values()) == Counter({1: 67, 2: 3, 3: 1})
    assert set(starts) - certificates.keys() == {"2021-02"}
    launch, summary = [], {}
    for bp in ("20", "50"):
        summary[bp] = {}
        for case in CASES:
            book = [account[s, bp, case] for s in starts]
            gains = [int(r["net"]) for r in book]
            payments = [int(r["paid"]) for r in book]
            hits = [r["period"] for r in book if int(r["net"]) >= 12*PAY]
            full = max(int(r.get("full_paid", r.get("met"))) for r in book)
            assert full <= 5
            if case == "hold":
                assert hits == starts[2:12] and all(certificates[t] <= 2 for t in hits)
                assert all(account[t, bp, case]["best_symbol"] == "BNB" for t in hits)
            else:
                assert not hits
            summary[bp][case] = dict(positive=sum(v>0 for v in gains), negative=sum(v<0 for v in gains),
                gains_at_least_48000=hits, median_net_usd=dollars(statistics.median(map(Decimal, gains))),
                highest_net_usd=dollars(max(gains)), lowest_net_usd=dollars(min(gains)),
                highest_paid_usd=dollars(max(payments)), most_full=full)
        for start in starts:
            out = dict(start=start, bp_per_side=bp,
                passive_first_impossible_month_at_free_highs=certificates.get(start, "unresolved"))
            for case in CASES:
                r = account[start, bp, case]
                out[case + "_net_usd"] = dollars(int(r["net"]))
                if case in ("pay", "draw"):
                    out[case + "_paid_usd"] = dollars(int(r["paid"]))
                    out[case + "_times_4000"] = int(r.get("full_paid", r.get("met")))
                    out[case + "_end_usd"] = dollars(int(r["end_cash"]))
            launch.append(out)
    return launch, summary


def deadlines():
    result = {}
    for line in rows("Pair.csv"):
        rate = line["bp"]
        ratio = lambda key: Fraction(int(line[key+"_num"]), int(line[key+"_den"]))
        a, b, ceiling = map(ratio, ("a", "b", "upper"))
        assert a >= b >= 1
        totals = {}
        for r in rows("Terms.csv"):
            if r["bp"] == rate:
                value = Fraction(int(r["gain_num"]), int(r["gain_den"]))
                weight = (a, b, 1)[int(r["block"])-1]
                totals.setdefault(r["symbol"], []).append(weight * value)
        assert all(len(values) == 3 for values in totals.values()) and len(totals)==3
        assert ceiling*(9 + 2*a + b) == sum(max(values) for values in totals.values())
        assert bool(int(line["excludes"])) == (ceiling < PAY) == (rate == "50")
        path = [r for r in rows("Schedule.csv") if r["bp"] == rate]
        assert len(path) == 12 and sum(int(r["fail"]) for r in path) == (rate == "50")
        assert int(path[-1]["free"]) == BASE + sum(int(r["net"]) for r in path) - 12*PAY
        result[rate] = dict(monthly_upper_usd_rounded=dollars(Decimal(ceiling.numerator)/ceiling.denominator),
            first_failure=next((r["month"] for r in path if int(r["fail"])), None),
            lowest_settled_usd=dollars(min(int(r["settled"]) for r in path)),
            end_after_twelve_debits_usd=dollars(int(path[-1]["free"])))
    return result


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
    assert sys.argv[1:] in (["build"], ["check"])
    info = compare()
    account, month = campaign()
    monthly, spans = continuation(month)
    launch, stats = fresh(account)
    out = {"MonthlyUSD.csv": make_csv(monthly), "SpansUSD.csv": make_csv(spans),
           "StartsUSD.csv": make_csv(launch)}
    info.update(reader=digest("verify_release.py"), accounts=len(account), months=sum(map(len, month.values())),
        annual=stats, hindsight_close=deadlines(),
        tables={key: hashlib.sha256(value).hexdigest() for key, value in out.items()})
    out["Evidence.json"] = (json.dumps(info, indent=2, sort_keys=True) + "\n").encode("ascii")
    for name, contents in out.items():
        path = ROOT / name
        if sys.argv[1] == "build" and not path.exists():
            with path.open("xb") as f:
                f.write(contents)
        assert path.read_bytes() == contents, name
    print("Verified", len(info["identical"]), "matching files and", len(account), "accounts.", digest("Evidence.json"))
