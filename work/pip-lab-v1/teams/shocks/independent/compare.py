"""Post-score comparison of locked independent outcomes to the lead's published files."""
from collections import Counter, defaultdict
import csv
from datetime import UTC, datetime
from itertools import pairwise, takewhile
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source import ROOT, LAB, NAMES, SCALE, digest, need, source_data, label, hour
from independent import START, TICKET, FEES, WINDOWS, result, required, observe, ratio
from run import commit

SELF = "747cd52952b80922c4d615568122edc57ff9729efdb41f179b9593b7ced3c31b"
LEAD = "e4aadb690997ccbc76c503e33b1a18acc11691a5c017af7f34ab39fcc168d846"
P = ROOT.parent


def as_json(path):
    return json.loads(path.read_bytes())


def checksum(path):
    return digest(path.read_bytes())


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def key(row):
    return "|".join(row[x] for x in ("window", "cost", "rule"))


def iso(t):
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%MZ")


def tree(a, b):
    need(type(a) is type(b), "type discrepancy")
    if type(a) is dict:
        need(a.keys() == b.keys(), "missing keys")
        return sum(tree(a[k], b[k]) for k in a)
    if type(a) is list:
        need(len(a) == len(b), "row length")
        return sum(tree(left, right) for left, right in zip(a, b, strict=True))
    need(a == b, "scalar discrepancy")
    return 1


def receipts():
    for f, h in ((ROOT / "Receipt.json", SELF), (P / "Receipt2.json", LEAD)):
        need(checksum(f) == h, f.name)
        for name, pin in as_json(f)["outputs"].items():
            need(checksum(f.parent / name) == pin, name)
    ours = as_json(ROOT / "Receipt.json")
    sealed = as_json(ROOT / "Before.json")
    need(checksum(ROOT / "Before.json") == ours["method"], "method hash")
    for name, pin in sealed["method"].items():
        need(checksum(ROOT / name) == pin, "independent code")
    lead = as_json(P / "Receipt2.json")
    start = as_json(P / "Started2.json")
    new = as_json(P / "Seal2.json")
    old = as_json(P / "Seal.json")
    need(new["data"] == old["data"], "new inputs after repair")
    need(all(new["method"][k] == v for k, v in old["method"].items()), "lead method changed")
    for name, pin in new["method"].items():
        need(checksum(P / name) == pin, "lead code " + name)
    need(lead["seal"] == start["seal"] == checksum(P / "Seal2.json"), "lead receipt")
    need(old["utc"] <= as_json(P / "Started.json")["utc"] < new["utc"] <= start["utc"] <= lead["utc"],
         "order of lead runs")
    need(sealed["utc"] <= ours["started"] <= ours["finished"] < lead["utc"], "order of reconstruction")
    original = (P / "run.py").read_text(encoding="utf-8")
    revised = (P / "run2.py").read_text(encoding="utf-8")
    replacement = "CODE = ('run2.py', 'Revision.md', 'Seal.json', 'Score.log', 'Started.json', "
    prev, main = original.split("def main(args):")
    prev = prev.replace("CODE = (", replacement).replace("past['outcomes']", "past['books']['majors']['outcomes']")
    for token in ("Seal", "Started", "Receipt"):
        main = main.replace(token + ".json", token + "2.json")
    need(prev + "def main(args):" + main == revised, "unexplained changes")
    return ours


def baseline(core):
    prior = as_json(LAB / "run01/arm-11.json")["books"]["majors"]["outcomes"]
    matches = {}
    for case in prior:
        name = "|".join([case["phase"], case["scenario"].replace("stress", "higher"), "adaptive"])
        fixed = list(takewhile(lambda t: t[5] == 620000, case["trades"]))
        need([s[0:5] + [s[7]] for s in fixed] == core[name]["sales"], "Adaptive benchmark " + name)
        matches[name] = len(fixed)
    earlier = rows(LAB / "teams/later_prices/Sales.csv")
    for fee in FEES:
        name = "extension|" + fee + "|adaptive"
        fixed = [[int(x["decision"]), x["symbol"], int(x["purchase"]), int(x["sale"]), x["reason"],
                  int(x["calendar_net"])] for x in earlier if x["case"] == "small" and x["rate"] == fee]
        need(fixed == core[name]["sales"], "later benchmark " + name)
        matches[name] = len(fixed)
    need(matches == {k: x["matched_fixed_size"] for k, x in as_json(P / "Comparison.json").items()},
         "baseline table")
    return sum(matches.values())


def monthly(core, diag):
    ledger = rows(P / "Monthly.csv")
    seen = set()
    for x in ledger:
        k = key(x)
        m = x["month"]
        need((k, m) not in seen, "duplicate month")
        seen.add((k, m))
        values = diag[k]["monthly"][m]
        months = [t[0] for t in core[k]["months"]]
        j = months.index(m)
        previous = diag[k]["monthly"][months[j-1]] if j else {}
        expected = {"opening_free": previous.get("free", START), "opening_settled": previous.get("net_balance", START),
                    "entries": values["debits"] // required(x["cost"]), "sales": core[k]["months"][j][1],
                    "net": core[k]["months"][j][2], "closing_free": values["free"],
                    "open_lots": values["open_count"], "open_cost": values["carry"], "marked_end": values["mark"],
                    "closing_settled": values["net_balance"], "debits": values["debits"], "credits": values["credits"]}
        need(set(expected) | {"window", "cost", "rule", "month"} == x.keys() and
             all(int(x[field]) == v for field, v in expected.items()), "monthly discrepancy " + k + " " + m)
    need(len(seen) == sum(len(v["months"]) for v in core.values()), "monthly omissions")
    return len(seen)


def review_table(data, core):
    sheet = rows(P / "Reviews.csv")
    controls = core["full|standard|adaptive"]["decisions"]
    recovery = core["full|standard|recovery"]["decisions"]
    for row, old, (t, names, _) in zip(sheet, controls, recovery, strict=True):
        d = t // 3600
        down = [q for q in data.values() if q[d-3].cl < q[d-27].cl]
        depressed = sum(sum(v[h].buyer for h in range(d-26, d-2)) * 2 <
                        sum(v[h].quote for h in range(d-26, d-2)) and
                        result(ratio(v[d-27].cl, v[d-1].cl), "higher") > 0 for v in down) if len(down) >= 5 else 0
        need(row == dict(decision=iso(t), complete="True", fallen=str(len(down)), broad=str(len(down) >= 5),
                         depressed=str(depressed), still_sell=str(depressed - len(names)),
                         ordered_candidates=" ".join(names), adaptive=" ".join(old[1])), "review row " + str(t))
    return len(sheet)


def orders(core, k):
    window, cost, rule = k.split("|")
    account = core[k]
    ticker_order = defaultdict(list)
    if rule in ("adaptive", "recovery", "first"):
        prior = k if rule != "first" else window + "|" + cost + "|recovery"
        included = {(s[0], s[1]) for s in account["sales"]}
        for t, names, flags in core[prior]["decisions"]:
            for symbol, status in zip(names, flags, strict=True):
                if status == "order" and (t, symbol) in included:
                    ticker_order[t].append(symbol)
    else:
        for t, name, *_ in account["sales"]:
            ticker_order[t].append(name)
    result_rows = {}
    for t, ranked in ticker_order.items():
        received = START + sum(x[-1] for x in account["sales"] if x[3] < t)
        held = sum(x[0] < t <= x[3] for x in account["sales"])
        for count, name in enumerate(ranked, held + 1):
            result_rows[t, name] = (count, received, received - count * required(cost))
    return result_rows


def sales(data, core, diag):
    tab = rows(P / "Sales.csv")
    seen = set()
    reserved = {k: orders(core, k) for k in core}
    compares = {k: {(p[0], p[1]): p[2:] for p in v["peers"]} for k, v in core.items()}
    for row in tab:
        k, index = key(row), int(row["sale_index"])
        need((k, index) not in seen, "duplicate sale")
        seen.add((k, index))
        t, name, bought, sold, why, gain = core[k]["sales"][index]
        d, symbol = t // 3600, name[:-4]
        book = data[symbol]
        final = hour(WINDOWS[row["window"]][1]) - 1 if why == "hold" else None
        observed = observe(data, d, symbol, final)
        slots, balance, room = reserved[k][t, name]
        debit = required(row["cost"])
        expected = dict(decision=iso(t), symbol=name, entry=iso(bought), sale=iso(sold), reason=why,
                        phase="low" if observed.intrabar else "open", reserved_slots=slots,
                        settled_at_decision=balance, free_after_reserving=room, gross=observed.gross,
                        debit=debit, credit=gain + debit, fixed=debit - TICKET,
                        proportional=observed.gross - gain - debit + TICKET, net=gain,
                        peer="", peer_exit="", peer_net="")
        floats = dict(entry_price=book[d+1].op / SCALE, ratio=observed.multiple)
        if row["rule"] == "recovery":
            def pressure(i, j):
                return (sum(book[h].buyer / SCALE for h in range(i, j)) /
                        sum(book[h].quote / SCALE for h in range(i, j)))
            floats.update(before=book[d-27].cl / SCALE, old_share=pressure(d-26, d-2),
                          recent_share=pressure(d-2, d))
            expected["delayed_room"] = result(ratio(book[d-27].cl, book[d+1].op), "higher")
            if (t, name) in compares[k]:
                other, sale, _, pnl = compares[k][t, name]
                expected.update(peer=other, peer_exit=iso(sale), peer_net=pnl)
        else:
            expected.update(before="", old_share="", recent_share="", delayed_room="")
        need(set(expected) | set(floats) | {"window", "rule", "cost", "sale_index"} == row.keys(),
             "sale column mismatch")
        need(all(str(value) == row[field] for field, value in expected.items()) and
             all(float(row[field]) == value for field, value in floats.items()), "sale discrepancy " + k + " " + str(index))
    need(len(seen) == sum(len(v["sales"]) for v in core.values()), "sale table omissions")
    return len(seen)


def diagnostics(core, diag):
    other = as_json(P / "Diagnostics.json")
    accounts = {key(x): x for x in rows(P / "Accounts.csv")}
    need(accounts.keys() == other.keys() == core.keys() == diag.keys(), "diagnostic keys")
    unfunded = 0
    for k, mine in diag.items():
        their, rec = other[k], core[k]
        names = Counter(x[1] for x in rec["sales"])
        statuses = Counter(s for _, _, flags in rec["decisions"] for s in flags)
        results = [x[-1] for x in rec["months"]]
        n = len(rec["sales"])
        month_pairs = list(pairwise(results))
        by_asset = {sym + "USDT": {"net": value, "n": names[sym + "USDT"]} for sym, value in mine["by_name"].items()}
        expected = dict(end=START + rec["net"], sales=n, wins=mine["wins"],
                        losses=sum(x[-1] < 0 for x in rec["sales"]), flat=sum(x[-1] == 0 for x in rec["sales"]),
                        gross=rec["gross"], fixed=mine["fees_fixed"], proportional=mine["fees_proportional"],
                        closed_net=rec["net"], distinct_entry_hours=mine["distinct_starts"],
                        positive_months=sum(x > 0 for x in results), negative_months=sum(x < 0 for x in results),
                        flat_months=results.count(0), peak_open=mine["simultaneous"], stops=mine["stops"],
                        opening_gaps=mine["opening_stops"], delayed_hurdle_failed=len(mine["delayed_hurdle_failures"]),
                        position_hours=mine["asset_hours"])
        additional = dict(credits=mine["credits"], debits=mine["debits"], principal=n*TICKET, by_name=by_asset,
                          distinct_entry_days=len({x[2]//86400 for x in rec["sales"]}),
                          adjacent_gains=sum(a > 0 and b > 0 for a, b in month_pairs),
                          adjacent_reversals=sum(a*b < 0 for a, b in month_pairs),
                          unresolved=None, entries=n, free=START + rec["net"])
        need(all(their[i] == q for i, q in (expected | additional).items()), "diagnostic totals " + k)
        need((their["settled_fall"]["maximum"], their["marked_fall"]["maximum"]) ==
             (rec["draw"], mine["marked_draw"]), "drawdown " + k)
        need(sum(their["occupancy_hours"][str(i)] for i in (1, 2, 3)) == mine["active_hours"],
             "occupied clock hours " + k)
        if rec["decisions"]:
            need(their["counts"] == statuses, "admission statuses " + k)
        expected.update(settled_fall=rec["draw"], marked_fall=mine["marked_draw"],
                        missing_entry=len(mine["missing_entry"]), unpriced=False, refusals=statuses["budget"],
                        paired=mine["matched"], paired_gap=mine["matched_difference"])
        pair = their["paired"]
        need((pair["n"], pair["distinct_decisions"], pair["distinct_peer_trades"], pair["net_gap"]) ==
             (mine["matched"], mine["matched_starts"], mine["unique_peers"], mine["matched_difference"]),
             "paired diagnostic " + k)
        for method, test in mine["without"].items():
            direct = their["omissions"][method]
            need((direct["remaining_net"], direct["remaining_sales"], direct["funded"]) ==
                 (test["net"], test["sales"], test["funded"]), "omission " + k)
            need(direct["end"] == (test["net"] + START if test["funded"] else None), "unfunded endpoint " + k)
            unfunded += not test["funded"]
            expected["without_best_" + method] = test["net"]
        need(set(expected) | {"window", "rule", "cost"} == accounts[k].keys() and
             all(str(value) == accounts[k][field] for field, value in expected.items()), "accounts table " + k)
    return unfunded


def compare():
    receipt = receipts()
    core, diag = as_json(ROOT / "Core.json"), as_json(ROOT / "Diagnostics.json")
    count = tree(core, as_json(P / "Core.json"))
    print("Core typed values", count, flush=True)
    calendar_reference = baseline(core)
    months = monthly(core, diag)
    unfunded = diagnostics(core, diag)
    print("Verified independent ledger, summaries, drawdowns and omissions", flush=True)
    data, raw = source_data()
    need(raw == as_json(ROOT / "Inputs.json"), "input receipt mismatch")
    review_rows = review_table(data, core)
    priced = sales(data, core, diag)
    screen = as_json(P / "Screen.json")
    for key_name in WINDOWS:
        name = key_name + "|standard|recovery"
        candidate = core[name]
        pressure = diag[name]
        controls = [core[key_name + "|standard|" + k]["net"] for k in ("adaptive", "three", "first", "sol", "cash")]
        expected = dict(hundred_standard_sales=len(candidate["sales"]) >= 100,
                        paired_advantage_when_matched=pressure["matched"] > 0 and pressure["matched_difference"] > 0,
                        prices_complete=raw["missing"] == 0,
                        profitable_higher=core[key_name+"|higher|recovery"]["net"] > 0,
                        robust_to_one_winner=pressure["without"]["sale"]["funded"] and candidate["without_best"] > 0,
                        standard_above_cash_and_comparisons=candidate["net"] > max(controls))
        need(expected == screen["by_window"][key_name]["criteria"] and
             all(expected.values()) == screen["by_window"][key_name]["all_met"], "historical screen")
    need(not any(screen[k] for k in ("actual_trades", "eligible_for_trading", "historical_screen", "unseen_observations")),
         "status")
    return dict(lead_receipt=LEAD, independent_receipt=SELF, script_sha256=checksum(Path(__file__).resolve()),
                same_method_after_reference_fix=True, equal_core=True, typed_core_values=count,
                archives=receipt["archives"], asset_hours=receipt["hours"], historical_adaptive_rows=calendar_reference,
                overlapping_account_reviews=receipt["reviews"], unique_review_hours=review_rows,
                sales=priced, peer_rows=receipt["peers"], months=months, cases=len(core),
                omission_scenarios=3*len(diag), unfunded_omissions=unfunded,
                exact_selection_differences=receipt["exact_nomination_differences"],
                exact_sale_differences=sum(len(v["binary64_difference"]) for v in diag.values()),
                qualifies=False, actual_sales=0)


if __name__ == "__main__":
    need(sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode and
         sys.flags.no_site and sys.flags.isolated, "use Python 3.12 -I -S -B")
    try:
        evidence = compare()
        print(json.dumps(evidence, indent=2))
        print("receipt", commit("Match.json", evidence, not (ROOT / "Match.json").exists(), True))
    except Exception as exc:
        suffix = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%f")
        commit("Compare-failure-" + suffix + ".json", dict(reason=str(exc)[:250],
               script=checksum(Path(__file__).resolve())), True, True)
        raise
