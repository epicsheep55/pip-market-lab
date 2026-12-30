"""PIP-199. Validate the four published clocks and costs without source events."""
from collections import Counter
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
UNIT = 1_000_000
BASE = 1_000_000_000
PRINCIPAL = 620_000
LIMIT = 800_000
START = 8_000_000
RATE = {"October": 5080, "December": 2575}
PRIOR = {"original": "creative_pools", "shifted": "pools_later"}
MARKS = {"opening": [104_220_000, 104_310_000], "late": [105_280_000, 105_260_000]}
SEAL = {"Sources.json": "a83b6e00a279d4d35cd18c7494e7939b45f3ae56c997210ae86b779e8858bbe3",
        "Pressure-plan.md": "e35667420eba603a0758cb0d3e55f9101e9f3fb2d74ca43c4422b5a7f21025c1",
        "../Plan.md": "45ed5da7b0a9c17406d8f4e7723cc91c554e31e43d9e8e4065130a1d868e5384"}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify_files():
    for file, digest in SEAL.items():
        require(sha256((HERE / file).read_bytes()).hexdigest() == digest, file)
    for file, digest in json.loads((HERE / "Sources.json").read_bytes()).items():
        require(sha256((HERE / file).read_bytes()).hexdigest() == digest, file)


def charge(mark, units):
    return ceil(F(mark * units, BASE))


def configurations(mark, price_per_byte):
    exact_fee = F(mark * 50_000, BASE)
    fee = ceil(exact_fee)
    outputs = {}
    for target in (0, 165, 170):
        for bridge in (False, True):
            name = ("target" + str(target)) if target else "existing"
            if bridge:
                name = name + "_and_bridge" if target else "bridge"
            sizes = ([target] if target else []) + ([165] if bridge else [])
            raw = [F(mark * (128 + n) * price_per_byte, BASE) for n in sizes]
            locked = sum(map(ceil, raw))
            debit = PRINCIPAL + fee + locked
            reserve = debit + fee
            unrounded = PRINCIPAL + exact_fee + sum(raw)
            first = floor(F(85 * debit, 100) + fee) + 1
            stop = 97 * PRINCIPAL > 85 * debit + 100 * fee
            exact_stop = 97 * PRINCIPAL > 85 * unrounded + 100 * exact_fee
            require((debit + fee <= LIMIT) == (unrounded + exact_fee <= LIMIT), "exact funding shift")
            require(stop == exact_stop, "exact stop shift")
            require((97 * PRINCIPAL // 100 >= first) == stop, "initial stop")
            require(100 * (first - 1 - fee) <= 85 * debit < 100 * (first - fee), "strict equality")
            outputs[name] = dict(locked=locked, opening_debit=debit, reserve=reserve, fits=reserve <= LIMIT,
                                 lowest_stop_gross=first, stop_possible=stop,
                                 unrounded_lowest_stop_gross=floor(F(85, 100) * unrounded + exact_fee) + 1)
    return outputs


def interval_check(provisional, mark):
    # All integer microdollar marks that map to the same upward-rounded provisional amount.
    low = ((provisional - 1) * BASE // 5_050_000) + 1
    high = (provisional * BASE) // 5_050_000
    compatible = list(range(low, high+1))
    require([m for m in compatible if m % 10_000 == 0] == [mark], "cent-grid solution")
    require(all(charge(m, 5_050_000) == provisional for m in compatible), "inverse rounding")
    fees = {charge(m, 50_000) for m in compatible}
    outcomes = set()
    for m in compatible:
        result = []
        for rate in RATE.values():
            for item in configurations(m, rate).values():
                result.extend((item["fits"], item["stop_possible"]))
        outcomes.add(tuple(result))
    require(len(outcomes) == 1, "funding or stop depends on cent-grid assumption")
    return dict(smallest=low, largest=high, count=len(compatible), fee_range=[min(fees), max(fees)],
                reverse_floor_range=[589_000 + 2*min(fees), 589_000 + 2*max(fees)],
                distinct_funding_and_stop_outcomes=len(outcomes))


def validate_entries(supplement, costs):
    count = 0
    for group in supplement["dated"] + supplement.get("dated_stress", []):
        method, = [name for name, rate in RATE.items() if rate == group["rate"]]
        options = costs[method]
        require(group["provisional_admitted"] == 0, "provisional")
        created = False
        bought = 0
        require(len(group["attempts"]) == 3, "dated attempt count")
        for row in group["attempts"]:
            require(row["bridge_needed"] == (not created), "improper bridge reuse")
            target, = [k for k in ("target165", "target170") if options[k]["locked"] == row["target"]]
            profile = options[target + ("" if created else "_and_bridge")]
            require(row["bridge_if_new"] == options["bridge"]["locked"], "bridge amount")
            require(row["target_only_reserve"] == options[target]["reserve"], "one-account amount")
            require(row["reserve"] == profile["reserve"] and row["estimate_fits"] == profile["fits"],
                    "allocation")
            if row["estimate_fits"]:
                bought += 1
                created = True
            count += 1
        require(bought == group["hypothetical_fits"], "hypothetical purchases")
    return count


def validate_prior_floors(supplement, fee):
    expected = {(i, rate) for i in range(1, 4) for rate in (75, 150)}
    rows = supplement["immediate"]
    require(len(rows) == 6 and {(r["rank"], r["haircut_bps"]) for r in rows} == expected,
            "prior reversal coverage")
    receipts = []
    for row in rows:
        require(row["minimum"] == 589_000 + 2*fee, "95 percent minimum")
        for state in ("unchanged", "post_buy"):
            values = row[state]
            require(values["state"] == "priced", "unpriced observation")
            gross = values["receipt"]
            require(values["meets_floor"] is (100 * (gross - fee - fee) >= 95 * PRINCIPAL), "95 percent")
            require(values["reuse_change"] == gross - fee - fee - PRINCIPAL, "reversal change")
            receipts.append(gross)
    return dict(comparisons=len(receipts), best_gross=max(receipts), passes=sum(g >= 589_000 + 2*fee
                for g in receipts), best_margin=max(receipts) - 589_000 - 2*fee)


def chronology():
    timeline = {}
    for label, start in (("opening", 5*60), ("late", 23*3600 + 15*60)):
        runs = []
        for offset in (0, 1380):
            begin = start + offset
            first = begin + 305
            end = first + 16*60
            require(begin % 60 == 0 and end <= start + 2700, "archive bounds")
            minutes = [((first + 60*j) // 60) - 1 for j in range(16)]
            require(minutes[0] == (begin // 60) + 4, "last closed minute")
            runs.append(dict(selection_start=begin, selection_end=begin+300, first=first, end=end,
                             conversion_start=minutes[0], conversion_last=minutes[-1]))
        a, b = runs
        require(b["selection_start"] - a["end"] == 115, "separation")
        require(b["conversion_start"] > a["conversion_last"], "conversion overlap")
        require(start + 2700 - b["end"] == 55, "remaining time")
        timeline[label] = runs
    delays = Counter(60*(j+2) + t2 - (60*j + t1)
                     for j in range(1, 14) for t1 in range(60) for t2 in range(60))
    require(set(delays) == set(range(61, 180)), "binding delay")
    return dict(seconds_after_midnight_and_conversion_minute_indices=timeline,
                signal_sale_pairs=sum(delays.values()), minimum_delay=min(delays), maximum_delay=max(delays))


def validate_cash(data, fee, december):
    counts = Counter()
    for choice in data["conditional"]:
        new = choice["setup"] == "new"
        require(choice["haircut_bps"] in (75, 150), "conversion assumption")
        for case in choice["cases"]:
            for strategy in ("clock", "separate"):
                account = case[strategy]
                ledger = account["ledger"]
                rows = account["rows"]
                require(len(rows) == 3, "three selections")
                require(sum(r["bridge"] for r in rows) == (december["bridge"]["locked"] if new else 0),
                        "shared bridge")
                paid = sale_fees = cash_in = known = open_debit = wins = closed = 0
                for row in rows:
                    allowed = {december["target165"]["locked"], december["target170"]["locked"]} if new else {0}
                    require(row["target"] in allowed and row["buy_fee"] == fee, "purchase costs")
                    debit = PRINCIPAL + fee + row["target"] + row["bridge"]
                    require(row["paid"] == debit and row["reserved"] == debit + fee <= LIMIT,
                            "paid vs reserved")
                    paid += debit
                    counts[row["status"]] += 1
                    due = row["due"]
                    signal = row["signal"]
                    if signal is not None:
                        require(1 <= signal <= 13 and due == signal + 2, "sale timing")
                        if row["reason"] == "profit":
                            require(strategy == "separate" and row["signal_change"] > 0, "profit trigger")
                    elif row["status"] == "unresolved_check":
                        require(due is None and case["cover"] == "strict", "unsettled decision")
                    else:
                        require(due == 15 and row["reason"] == "deadline", "calendar sale")
                    if row["status"] == "sold":
                        closed += 1
                        net = row["recovered"]
                        require(row["sale_fee"] > 0 and net + row["sale_fee"] > 0, "gross proceeds")
                        require(net - debit == row["change"], "sold cash")
                        cash_in += net
                        sale_fees += row["sale_fee"]
                        known += net - debit
                        wins += int(net > debit)
                        if net < 0:
                            counts["negative_net_receipts"] += 1
                    else:
                        require(row["status"] in ("unresolved_sale", "unresolved_check"), "missing case")
                        require(row["change"] is row["recovered"] is None, "invented recovery")
                        if row["status"] == "unresolved_sale":
                            require(row["missing_at"] == due, "missing due window")
                        open_debit += debit
                cash = START + cash_in - paid
                require(cash == START + known - open_debit, "held principal")
                locked = paid - 3*(PRINCIPAL + fee)
                expected = dict(cash=cash, paid=paid, recovered=cash_in, sale_fees=sale_fees, entries=3,
                                buy_fees=3*fee, reserve=paid+3*fee, closed=closed, unresolved=3-closed,
                                locked=locked, net_closed=known, open_debit=open_debit, wins=wins,
                                terminal=None if open_debit else cash, change=None if open_debit else known,
                                before_deposits=None if open_debit else known+locked, complete=not open_debit)
                for key, value in expected.items():
                    require(ledger[key] == value, f"ledger mismatch {key}")
                counts["ledgers"] += 1
                counts["incomplete_ledgers"] += int(bool(open_debit))
    require(counts["ledgers"] == 16, "ledger count")
    return dict(counts)


def evaluate(folder, period, mark):
    base = HERE / "../../" / folder
    data = json.loads((base / (period + ".json")).read_bytes())
    supplement = json.loads((base / "Supplement.json").read_bytes())["results"][period]
    published = data["admission"]
    preliminary = charge(mark, 5_050_000)
    fee = charge(mark, 50_000)
    fallback = interval_check(published["provisional"], mark)
    require(published["allowance"] == LIMIT, "ceiling")
    require(preliminary == published["provisional"], "provisional reserve")
    require(400_000 + preliminary == published["minimum_required"] > LIMIT, "minimum refusal")
    require(PRINCIPAL + preliminary == published["ticket_required"] > LIMIT, "ticket refusal")
    require(data["admitted"] == 0 and data["unchanged_cash"] == START, "refusal balance")
    require(published["minimum_immediate_receipt"] == 589_000 + 2*fee, "gross at 95%")
    costs = {label: configurations(mark, rate) for label, rate in RATE.items()}
    for scenario in costs.values():
        require({k for k, v in scenario.items() if v["stop_possible"]} == {"existing"}, "stop profiles")
    checks = validate_entries(supplement, costs)
    floors = validate_prior_floors(supplement, fee)
    require(floors["best_gross"] < fallback["reverse_floor_range"][0], "floor marked ambiguously")
    ledger = validate_cash(data, fee, costs["December"])
    return dict(mark=mark, minimum_required=400_000+preliminary, ticket_required=PRINCIPAL+preliminary,
                fee_each=fee, minimum_gross=589_000+2*fee, rounding_range=fallback, cash_if_refused=START,
                actual_admitted=0, accounts=costs, verified_setup_rows=checks,
                earlier_activity_reversals=floors, earlier_conditional_ledgers=ledger)


def build():
    verify_files()
    periods = {time + "_" + clock: evaluate(folder, time, marks[pos])
               for time, marks in MARKS.items() for pos, (clock, folder) in enumerate(PRIOR.items())}
    return dict(scope="PIP-199 critic. Four fixed decision times and prior activity results only.",
                source_hashes=SEAL, program_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                money="integer millionths USD", timing=chronology(), windows=periods,
                raw_prices_recreated=False, guaranteed_minimum=None, verified_vetoes=None)


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--record"]), "arguments")
    summary = build()
    result = (json.dumps(summary, indent=2) + "\n").encode()
    target = HERE / "Costs.json"
    if sys.argv[1:]:
        with target.open("xb") as output:
            output.write(result)
    require(target.read_bytes() == result, "retain prior receipt and inspect mismatch")
    print("Four periods matched. All 64 historical conditional ledgers and 48 immediate checks verified.")
