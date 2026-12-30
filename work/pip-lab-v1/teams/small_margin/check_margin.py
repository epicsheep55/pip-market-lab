"""Control checks against archived records. Only this folder's replay is loaded."""
import csv
import json
import sys
from datetime import datetime
from decimal import Decimal as D
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay_margin as m


def equal(left, right):
    if left != right:
        raise AssertionError((left, right))


def baseline(result, decisions):
    release = json.loads((m.ORIGINAL / "Release.json").read_bytes())["files"]
    originals = {}
    for name in ("Accounts.csv", "Sales.csv", "Reviews.csv"):
        path = m.ORIGINAL / name
        key = path.relative_to(m.LAB).as_posix()
        originals[key] = m.digest(path)
        equal(originals[key], release[key])
    zero = result["cases"]["0"]
    records = {}
    for kind, account in (("lot", zero), ("sol", zero["sol"])):
        case = "all/10/" + kind
        with (m.ORIGINAL / "Sales.csv").open(encoding="ascii", newline="") as f:
            saved = [r for r in csv.DictReader(f) if r["case"] == case]
        equal(len(saved), 266 if kind == "lot" else 1)
        equal(account["count"], len(saved))
        for sale, frozen in zip(account["sales"], saved, strict=True):
            for index, name in enumerate(m.FIELDS):
                equal(sale[index], D(frozen[name]) if index >= 5 else frozen[name])
        with (m.ORIGINAL / "Accounts.csv").open(encoding="ascii", newline="") as f:
            summary, = [r for r in csv.DictReader(f)
                        if (r["window"], r["adverse_bp"], r["kind"]) == ("all", "10", kind)]
        for key in ("cash", "net"):
            equal(account[key], D(summary[key]))
        equal(account["without_best"], D(summary["no_best"]) if summary["no_best"] else None)
        equal(account["unresolved"], None)
        equal(summary["unresolved"], "")
        for field, value in account["counts"].items():
            if field != "abstain":
                equal(value, int(summary[field]))
        records[case] = dict(sales=len(saved), fields=len(saved) * len(m.FIELDS),
                             exact=True, maximum_absolute_difference="0")

    by_sale = {r[0]: r for r in zero["sales"]}
    with (m.ORIGINAL / "Reviews.csv").open(encoding="ascii", newline="") as f:
        saved = [r for r in csv.DictReader(f) if r["case"] == "all/10/lot"]
    equal(len(saved), 2056)
    for row, original in zip(decisions["0"], saved, strict=True):
        equal(row[0:2], [original["decision_utc"], original["symbol"]])
        match row[2:]:
            case ["sold"]:
                expected = ("sale", by_sale[row[0]][4])
            case ["rejected_close" | "rejected_open" as stage, reason]:
                if reason == "base":
                    # Verify that the aggregate base check here was a minimum rejection.
                    limits = json.loads((m.ORIGINAL / "Rules.json").read_bytes())[row[1]]
                    equal(D(original["units"]) < D(limits["minimum"]), True)
                expected = ({"base": "base_min", "floor": "lot_floor"}[reason], stage.split("_")[1])
            case [label]:
                expected = (label, "")
            case _:
                raise AssertionError(row)
        equal(expected, (original["disposition"], original["stage"]))
    return dict(receipts=originals, sales=records, exact_active_decisions=len(saved))


def account_identities(account, fee, rules, passive):
    cash = D(8)
    prior = ""
    for row in account["sales"]:
        decision, symbol, entry, sold, reason, units, buy, sale, debit, credit, net, settled = row
        equal(prior < decision < entry <= sold, True)
        equal((datetime.fromisoformat(entry) - datetime.fromisoformat(decision)).total_seconds(), 3600)
        if not passive:
            hours = (datetime.fromisoformat(sold) - datetime.fromisoformat(entry)).total_seconds() / 3600
            equal(reason == "stop" and 0 <= hours < 24 or reason == "time" and hours == 24, True)
        else:
            equal((symbol, reason, sold), ("SOL", "time", m.stamp(m.END - m.HOUR)))
        rule = rules[symbol]
        equal(units % rule["step"], D(0))
        equal(rule["minimum"] <= units <= rule["maximum"], True)
        for price in (buy, sale):
            equal(price % rule["tick"], D(0))
            equal(max(rule["min_funds"], rule["quote_min"]) <= price * units <= rule["quote_max"], True)
        principal = units * buy
        exit_value = units * sale
        equal(principal >= D(".42"), True)
        equal(debit, principal + principal / 1000 + fee)
        equal(credit, exit_value - exit_value / 1000 - fee)
        equal(net, exit_value - principal - (exit_value + principal) / 1000 - 2 * fee)
        cap = min(cash / 10, D(".62"))
        equal(debit <= cap < debit + rule["step"] * buy * D("1.001"), True)
        cash += net
        equal(cash, settled)
        prior = sold
    equal(account["cash"], cash)
    if account["best_gain"] is not None:
        equal(account["without_best"], cash - max(r[10] for r in account["sales"]))
    equal(account["unresolved"], None)
    return len(account["sales"])


def synthetic():
    hour, t = m.HOUR, m.START
    fee = D(".0031")
    settings = dict(tick=D(".01"), step=D(".001"), minimum=D(".001"),
                    maximum=D(1000), min_funds=D(".1"), quote_min=D(".1"), quote_max=D(1000000))
    one = m.Bar(D("10"), D("9.5"), D("10"))
    series = {t + hour * i: one for i in range(-1, 26)}
    def run(data, rule=settings, signal=True, passive=False):
        return m.replay({"SOL": rule}, {"SOL": data}, [(t, "SOL", signal)], 3100, passive)[0]
    tests = []
    for gap, key in ((1, "missed_entry"), (-1, "missed_history")):
        data = dict(series)
        del data[t + gap * hour]
        trial = run(data)
        equal((trial["counts"][key], trial["cash"]), (1, D(8)))
        tests.append(key + " leaves full cash")
    for gap in (2, 25):
        data = dict(series)
        del data[t + gap * hour]
        trial = run(data)
        equal((trial["cash"], trial["net"], trial["unresolved"]["hour"]),
              (None, None, m.stamp(t + gap * hour)))
        equal(trial["unresolved"]["uninvested"], D(8) - trial["unresolved"]["debit"])
        tests.append(f"missing hour {gap} withholds ending cash")
    equal(run(series, signal=False)["counts"]["missed_history"], 1)
    tests.append("incomplete panel vetoes a nomination")
    equal(run(series, passive=True)["cash"], None)
    tests.append("passive position cannot skip a missing hour")
    data = dict(series)
    data[t + 2 * hour] = m.Bar(D("8.1"), D("8"), D("8.1"))
    sale = run(data)["sales"][0]
    equal((sale[4], sale[7]), ("stop", D("8.09")))
    tests.append("stop on gap uses lower opening then ticks down")
    data[t + 2 * hour] = m.Bar(D(1), D(1), D(1))
    trial = run(data)
    equal((trial["unresolved"]["reason"], trial["cash"]), ("quote", None))
    tests.append("ineligible sale leaves open debit")
    trial = run(series, {**settings, "min_funds": D(".55")})
    equal((trial["counts"]["rejected_close"], trial["cash"]), (1, D(8)))
    tests.append("insufficient stressed proceeds veto purchase")
    data = dict(series)
    data[t + hour] = m.Bar(D(210), D(209), D(210))
    trial = run(data, {**settings, "minimum": D(".01")})
    equal((trial["counts"]["rejected_open"], trial["cash"]), (1, D(8)))
    tests.append("failed second gate incurs no charge")
    equal(m.size(settings, D("10"), D("4.21"), fee), "budget")
    tests.append("charge reserved before principal minimum")
    base = m.size(settings, D("10"), D(8), D(0))
    raised = m.size(settings, D("10"), D(8), D(".0062"))
    equal((base.units, raised.units), (D(".061"), D(".061")))
    equal(raised.debit - base.debit, D(".0062"))
    tests.append("when quantity holds, buy debit rises exactly by fee")
    with_step = {**settings, "step": D(".0001")}
    original = m.size(with_step, D("10"), D(8), D(0))
    adjusted = m.size(with_step, D("10"), D(8), fee)
    equal((original.units, adjusted.units), (D(".0618"), D(".0615")))
    tests.append("reserved fee reduces quantity when near a step")
    return tests


if __name__ == "__main__":
    freeze = json.loads((HERE / "Freeze.json").read_bytes())
    for item, path in zip(freeze, [Path(m.__file__), m.PLAN, m.ORIGINAL / "Release.json"], strict=True):
        equal(item["Hash"].lower(), m.digest(path))
    checks = dict(synthetic=synthetic())
    results, audits = m.compute()
    archive = HERE / "Result.json"
    equal(archive.read_bytes(), (m.encode(results) + "\n").encode("ascii"))
    checks["zero"] = baseline(results, audits)
    rules = {s: {k: D(v) for k, v in r.items()}
             for s, r in json.loads((m.ORIGINAL / "Rules.json").read_bytes()).items()}
    for kind, passive in (("active", False), ("passive", True)):
        checks[kind + "_sales_reconciled"] = sum(
            account_identities(c["sol"] if passive else c, D(f) / 1000000, rules, passive)
            for f, c in results["cases"].items())
    checks["result_sha256"] = m.digest(archive)
    checks["checker_sha256"] = m.digest(Path(__file__))
    checks["python"] = sys.version.split()[0]
    print(json.dumps(checks, indent=2))
    (HERE / "Checks.json").write_bytes((json.dumps(checks, indent=2) + "\n").encode("ascii"))
