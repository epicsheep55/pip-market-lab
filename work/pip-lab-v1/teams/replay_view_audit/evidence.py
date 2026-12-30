"""Independent offline evidence checks for the historical PIP-68 exhibit, Python 3.12."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
ROOT = LAB.parents[1]
PUBLISH = ROOT / "outputs/Pip-Replay/Start.html"
REVIEW = LAB / "replay_view"
RESULTS = (
    "opening_trial/Replay-2.json", "pump_trial/Replay.json", "rate_cases/Dated-2.json",
    "pilot_rules/Paths-2.json", "price_limits/Bounds.json",
)
DESIGNS = ("opening_trial/Design-2.json", "pump_trial/Design.json", "rate_cases/Design-2.json",
           "pilot_rules/Design-2.json")
MARKS = "pump_trial/Marks.json"
CHECKS = ("teams/opener_replica/comparison.json", "teams/pump_replica/comparison.json",
          "rate_cases/Comparison.json", "teams/pump_stop_review/Agreement.json", "price_limits/Matched.json")
PINS = dict(zip(RESULTS + DESIGNS + (MARKS,) + CHECKS, (
    "db622475f436c4e77f9b894ac374541ba134d0ae2a4a73ec4a611f5fda7af864",
    "d3c9388f5bec702928248188001385fa1f6453d53e192e214ef40b53b638a93a",
    "3e21ac5868dda20a95e7f0ab222c079a829b9735011fcb285a6da9d0d360248c",
    "9a0e6cb328bd2696814fe97bbd4693292c99f3630f7d55035605abadbfb31002",
    "6e80b568b7c4c386f94b559f0bd9c01e8e109cda24d060f146c2c2fdb71e71d5",
    "ba12f5b793f0a10dd84f7a51ff744cc715394b7bee41dc03fd8efb2742c02df2",
    "207e9380a5bf8ea2ad1096084509679a2fcbd940b827bc3d784b305786fe6ce1",
    "19fd515d8868608872bfd130118b78dfa96cde7808eaa76b41c98506acbd1362",
    "530bbe48c997512d20338972b4c6401dce3751e1fe309bf879ce3625f8303e07",
    "01104dedcdd7c58fe979fce64cd136838dca7d44ad5489f7cf6a2c830a821f49",
    "acf412cad264c13ce9aa2b467f0abd863435382d87a30605b114941157973e77",
    "e5b771ae98f2f27abd6355e9e5ce7a1c7c433f6b34fc6c4cda614d93c9ac9133",
    "0d7d2cac2e46f5e1d1138b6f06ab8e19ae5bb4f2c5b0588b4ef44221e4fc69c1",
    "a7f32423400aebc350adf0108b132206cb993d06ec71a17d8e8e61f74f469164",
    "e35cd65349e808e312bb0efb23283fb81db9a0b514bc6fb5be138055174a0a63",
), strict=True))
ACCOUNTS = ("reuse", "target", "target_bridge")
AMOUNTS = (420000, 620000)
CASES = ("reference", "standard", "stress")


def require(ok, context):
    if not ok:
        raise ValueError(context)


def no_duplicates(pairs):
    obj = {}
    for k, v in pairs:
        require(k not in obj, "duplicate JSON key")
        obj[k] = v
    return obj


def load_json(raw):
    def reject(s):
        raise ValueError("nonfinite JSON number")
    return json.loads(raw, object_pairs_hook=no_duplicates, parse_constant=reject)


def compact(obj):
    return json.dumps(obj, separators=(",", ":"), sort_keys=True, allow_nan=False)


def eq(actual, expected, label):
    """Compare all fields and types, including arrays, false versus zero, and null."""
    require(type(actual) is type(expected), label + " type")
    if type(expected) is dict:
        require(actual.keys() == expected.keys(), label + " keys")
        for k in expected:
            eq(actual[k], expected[k], label + "." + k)
    elif type(expected) is list:
        require(len(actual) == len(expected), label + " length")
        for i, val in enumerate(expected):
            eq(actual[i], val, f"{label}[{i}]")
    else:
        require(actual == expected, label + " value")
        if type(actual) is int:
            require(abs(actual) < 2**53, label + " inexact JS integer")


def source_files():
    sources = {}
    for rel, pin in PINS.items():
        p = LAB / rel
        require(p.resolve() == p, rel + " redirected file")
        raw = p.read_bytes()
        require(sha256(raw).hexdigest() == pin, rel + " hash")
        sources[rel] = load_json(raw)
    for source, design in zip(RESULTS[:4], DESIGNS, strict=True):
        eq(sources[source]["seal"], PINS[design], source + " design")
    for i, name in enumerate(("early", "late")):
        path = Path(RESULTS[i])
        eq(sources[DESIGNS[2]]["archives"][name],
           [path.parent.name, Path(DESIGNS[i]).name, path.name, PINS[DESIGNS[i]], PINS[RESULTS[i]]],
           name + " rate provenance")
    o, p, r, t, s = (sources[q] for q in CHECKS)
    p = p["details"]
    eq([o["operator"]["replay"], p["operator_result"], r["rate_5080"], t["primary_sha256"], s["main"]],
       [PINS[q] for q in RESULTS], "comparison provenance")
    eq([o["unchanged_selection_and_outcomes"], o["scenarios"], p["matched"], p["leader_rows"],
        r["assumptions"], r["discrepancies"], t["actual_orders"], s["mismatches"]],
       [True, 18, True, 18, 72, 0, 0, 0], "comparison checks")
    return sources


def ceiling(n, d):
    return -(-n // d)


def case_key(row):
    return row["input"], row["case"], row["accounts"]


def check_case(row, prices, rate, count, base):
    amount, case, account = case_key(row)
    tag = str((prices, rate, amount, case, account))
    q, c = row["single"], row["coverage"]
    buy, sell = prices
    fee = 100000 if case == "stress" else 50000
    convert = lambda raw, mark: ceiling(raw * mark, 10**9)
    fees = convert(fee, buy) + convert(fee, sell)
    deposits = sum(convert(rate * (128 + b), buy) for b in (170, 165)[:ACCOUNTS.index(account)])
    reserve = amount + deposits + 2 * convert(fee, buy)
    state = "capacity" if reserve > 800000 else ("priced" if buy == 105280000 else "unpriced")
    eq([q[k] for k in ("fees", "locked", "reserve", "budget", "result", "opening")],
       [fees, deposits, reserve, reserve <= 800000, state, "priced"], tag + " cash requirement")
    if state == "capacity":
        require(not set(q) & {"returned", "economic", "spendable", "zero_economic", "zero_spendable"},
                tag + " blocked result")
    else:
        net = q.get("returned", 0) - fees - amount
        eq([q["zero_economic"], q["zero_spendable"]], [net, net - deposits], tag + " stress")
        if state == "priced":
            eq([q["economic"], q["spendable"], q["closing"]], [net, net - deposits, "priced"],
               tag + " net")
        else:
            require(q["closing"] == "absent" and not set(q) & {"returned", "economic", "spendable"},
                    tag + " unknown sale must remain unvalued")
    outcomes = c["outcomes"]
    done, missing, blocked = (outcomes[k] for k in ("priced", "unpriced", "capacity"))
    eq([sum(outcomes.values()), c["opportunities"], sum(c["purchases"].values())],
       [count] * 3, tag + " denominators")
    eq([c["purchases"]["priced"], sum(c["sales"].values()), c["sales"].get("priced", 0)],
       [done + missing + blocked, done + missing, done], tag + " disposition")
    for k in ("economic", "spendable"):
        col = c[k]
        eq(sum(col[m] for m in ("gains", "losses", "flat")), done, tag + " closed outcomes")
    if done:
        eq(c["economic"]["total"] - c["held"], c["spendable"]["total"], tag + " total")
        eq(c["network"], fees * done, tag + " network")
    else:
        require(c["held"] is None and c["network"] is None and c["economic"]["total"] is None
                and c["spendable"]["total"] is None, tag + " empty results")
    if base:
        prev, new = Counter(), Counter()
        for label, n in row["transitions"].items():
            x, y = label.split(" to ")
            prev[x] += n
            new[y] += n
        require(prev == Counter(base["coverage"]["outcomes"]) and new == Counter(outcomes),
                tag + " transition counts")
        original = base["single"]
        hypothetical = (original["economic"] - deposits if state == "capacity"
                        and original["result"] == "priced" else None)
        eq(row["hypothetical_if_ignored"], hypothetical, tag + " hypothetical")


ADDITIONAL = {
    "teams/dated_replica/agreement.json": "2683fcf972a883af6aea25c53b2f2b61f7981d23a9179bdd2b10946e61ccfba1",
    "teams/feasible_review/Checks.json": "5acd4b2f652e91b90ccc57c71e92a2424d8abfbe945d31e84e2d3ef5b1cc2db2",
}
PINS.update(ADDITIONAL)
MANIFEST_INPUTS = {k: PINS[k] for k in RESULTS + CHECKS + tuple(ADDITIONAL)}


def check_exits(rows, late, agreement):
    expected = set(product(AMOUNTS, ACCOUNTS, (10, 30)))
    counts, seconds = Counter(), set()
    losses = 0
    for i, x in enumerate(rows):
        tag = f"path[{i}]"
        principal, acct, interval = (x[k] for k in ("principal", "accounts", "cadence"))
        key = (principal, acct, interval)
        require(key in expected, tag + " duplicate or unknown")
        expected.remove(key)
        timed = late[(principal, "standard", acct)]["single"]
        p = x["path"]
        eq([p["principal"], p["size"], x["timed"], p["basis"]],
           [principal, timed["quantity"], timed["spendable"], principal + timed["locked"] + 5264],
           tag + " opening")
        signals, seen = [], Counter()
        for n, tick in enumerate(p["ticks"], 1):
            eq(tick["elapsed"], interval * n, tag + " cadence")
            seconds.add(tick["elapsed"])
            if tick["result"] == "sale":
                signals.append((tick["elapsed"], tick["delay"], tick["signal"]))
                seen[tick["signal"]] += 1
            else:
                seen["net_failed" if tick["result"] == "too_small" else tick["result"]] += 1
        eq(dict(seen), p["counts"], tag + " tick counts")
        counts.update(seen)
        remain, gross, fees = p["size"], 0, 0
        eq([(s["elapsed"], s["delay"], s["trigger"]) for s in p["sales"]], signals, tag + " signals")
        for s in p["sales"]:
            require(0 < s["sold"] <= remain, tag + " invalid sale")
            remain -= s["sold"]
            eq(s["remaining"], remain, tag + " token balance")
            gross += s["credited"]
            fees += s["fee"]
        r = p["conditional"]
        net = gross - fees - p["basis"]
        eq([r["remaining"], r["sale_proceeds"], r["sale_fees"], r["available_change"], r["closed_change"]],
           [remain, gross, fees, net, None if remain else net], tag + " net cash and closed status")
        allocation = Fraction(remain * p["basis"], p["size"])
        eq([Fraction(r["unallocated"]), Fraction(r["realized"])], [allocation, net + allocation],
           tag + " unpriced inventory")
        if not remain:
            require(net < 0, tag + " unexpected full close")
            losses += 1
    require(not expected, "missing paths")
    eq(dict(counts), agreement["counts"], "exit decisions")
    totals = [len(rows), sum(counts.values()), len(seconds), losses, len(rows) - losses]
    eq(totals, [12, 384, 95, 6, 6], "exit totals")
    eq(totals, [agreement[k] for k in ("matched_paths", "matched_observations", "distinct_sampled_seconds",
                                      "losses_among_complete", "still_open")], "exit agreement")
    return {"paths": len(rows), "sampled_seconds": len(seconds), "ticks": sum(counts.values()),
            "signals": dict(counts), "closed_losses": losses, "still_open": len(rows) - losses}


def check_sizes(rows, checks):
    grid = set(product((420000, 620000, 820000), (165, 170), (9995, 10000, 10005),
                       ("none", "target", "bridge_only", "both"), (False, True)))
    stats = {"Main.csv": Counter(), "Bridge-only.csv": Counter()}
    for i, row in enumerate(rows):
        x, out = row["example"], row["result"]
        plan, width, rate, setup, allow = key = tuple(x[k] for k in ("plan", "width", "rate", "created", "measure"))
        tag = f"size[{i}]"
        require(key in grid, tag + " duplicate or unknown")
        grid.remove(key)
        eq([x["price"], x["fee"]], [6000, 50000], tag + " price and fee")
        low, high = min(10000, rate), max(10000, rate)
        target, bridge = 2575 * (width + 128), 2575 * (165 + 128)
        actual = {"none": 0, "target": target, "bridge_only": bridge, "both": target + bridge}[setup]
        target_raw = plan * 10000 // rate
        floor = ceiling(420000 * 10000, low)
        # Each lamport at $60/SOL costs 0.06 microdollars.
        def adjusted(hold):
            maximum = (820000 * 10000 - (hold + 50000) * 600) // high
            return min(maximum, max(target_raw, floor))
        initial = adjusted(5000000)
        measure = int(allow and initial < target_raw)
        hold = target + bridge if measure else 5000000
        amount = adjusted(hold)
        debit = amount * high
        cost = (debit + (actual + 50000) * 600) * 10
        mark = cost * 85 + 3000 * 10**7
        margin = amount * low * 970 - mark
        reverse = ceiling(95 * debit + 6000 * 10**6, low * 100)
        strict = mark // (low * 1000) + 1
        possible = margin > 0
        eq(out, dict(above_mark_1e13=mark, actual_deposit_lamports=actual, changed_from_screen=int(amount != plan),
                     converted_target_raw=target_raw, cost_1e11=cost, debit_1e10=debit, final_raw=amount,
                     floor_raw=floor, initial_raw=initial, low_principal_1e10=amount * low, margin_1e13=margin,
                     measured=measure, necessary_reverse_raw=max(reverse, strict) if possible else None,
                     reserve_lamports=hold, reverse_95_min_raw=reverse, reverse_stop_min_raw=strict,
                     state="possible" if possible else "stop"), tag)
        group = stats["Bridge-only.csv" if setup == "bridge_only" else "Main.csv"]
        group.update(rows=1, measurement_used=measure, different_amount_from_screen=int(amount != plan),
                     upper_mark_permits=int(possible), strict_stop_requires_larger_reverse=int(possible and strict > reverse))
    require(not grid, "missing size cases")
    for name, result in stats.items():
        eq(dict(result), {k: checks[name][k] for k in result}, name + " controls")
    return dict(sum(stats.values(), Counter()))


def build_evidence():
    sources = source_files()
    early, late, dates, exits, sizes = (sources[k] for k in RESULTS)
    eq(dates["rate"], 5080, "October deposits")
    eq(sources["teams/dated_replica/agreement.json"]["operator"], PINS[RESULTS[2]], "dated review")
    eq(late["results"]["marks"], PINS[MARKS], "late marks")
    marks = sources[MARKS]["marks"]
    marked = [Decimal(marks[k]["price"]) * 10**6 for k in ("buy", "sell")]
    require(marked == [105280000, 105250000], "late price scale")
    prices = {"early": early["results"]["prices"], "late": list(map(int, marked))}
    eq(prices["early"], [104220000, 104350000], "early price scale")
    periods, report = {}, {"source_hashes": PINS.copy(), "periods": {}}
    for name, record in (("early", early), ("late", late)):
        orig, octo = record["results"], dates["periods"][name]
        summary = orig["summary"]
        eq([octo["summary"], octo["prices"]], [summary, prices[name]], name + " October anchors")
        count = summary["choices"]
        eq([sum(summary["quotes"][k].values()) for k in ("buy", "sell")], [count] * 2, name + " quotes")
        base = {case_key(r): r for r in orig["scenarios"]}
        for rate, cases in ((2575, orig["scenarios"]), (5080, octo["scenarios"])):
            require(len(cases) == 18 and {case_key(r) for r in cases} == set(product(AMOUNTS, CASES, ACCOUNTS)),
                    name + " case coverage")
            for r in cases:
                check_case(r, prices[name], rate, count, base[case_key(r)] if rate == 5080 else None)
        periods[name] = dict(summary=summary, prices=prices[name], december=orig["scenarios"], october=octo["scenarios"])
        report["periods"][name] = {"choices": count, "prices": prices[name], "controls": 36,
                                   "leader_results": dict(Counter(r["single"]["result"] for k in ("october","december")
                                                                  for r in periods[name][k]))}
    require(exits["results"]["acquisition_prohibited"] is True and
            all(z["fit"] is False for z in exits["results"]["reserve"]), "exit eligibility")
    stops = exits["results"]["paths"]
    report["stops"] = check_exits(stops, base, sources[CHECKS[3]])
    eq([sizes["orders"], sizes["example_possible"]], [0, 114], "sizing outcomes")
    size_checks = sources["teams/feasible_review/Checks.json"]
    for name in ("Main.csv", "Bridge-only.csv"):
        eq(sizes["pins"][name], size_checks[name]["sha256"], name + " hash")
    report["size"] = check_sizes(sizes["examples"], size_checks)
    data = dict(periods=periods, stops=stops, size=sizes["examples"])
    report["canonical_payload_sha256"] = sha256(compact(data).encode()).hexdigest()
    return data, report


if __name__ == "__main__":
    _, result = build_evidence()
    result.pop("source_hashes")
    print(json.dumps(result, indent=2))

