"""Exact necessary conditions for PIP-65. No imports from the application or its studies."""
import csv
from fractions import Fraction as F
from hashlib import sha256
from io import StringIO
import itertools
import json
from math import ceil, floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
TRIAL = HERE.parents[1] / "pump_trial"
PIN = "961e3e4164d6badc14fcef104fa1989325802165effefad55ba171992979bde0"
REPLAY = "d3c9388f5bec702928248188001385fa1f6453d53e192e214ef40b53b638a93a"
TICKETS = (420_000, 620_000)
CASES = {"reference": (0, 50_000), "standard": (75, 50_000), "stress": (150, 100_000)}
ACCOUNTS = ("reuse", "target", "target_bridge")
RENT = {165: 754_475, 170: 767_350}
CAP, MINIMUM, FEE, INITIAL_RENT = 800_000, 420_000, 50_000, 5_000_000
BUY, SELL = F("105.28"), F("105.25")
RATE = BUY / 1000  # microdollars per lamport
EXIT = FEE * RATE


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_checked(path, expected):
    require(path.resolve() == path and path.is_file() and not path.is_symlink(), path.name)
    body = path.read_bytes()
    require(sha256(body).hexdigest() == expected, path.name)
    return body


def inputs():
    files = json.loads(read_checked(HERE.parent / "venue_fit/Sources.json", PIN))["files"]
    sources = {}
    for name in ("core/limits", "live/admission", "live/preflight", "live/tokens", "live/exchange",
                 "agents/proof", "agents/trade"):
        path = f"outputs/crypto_consensus/{name}.py"
        sources[name] = read_checked(ROOT / path, files[path]).decode("utf-8-sig")
    a = sources["live/admission"]
    require(all(s in a for s in (
        "floor_units * maximum_rate / MICRO + (FEE_CAP + RENT_CAP) * unit_fee <= cap",
        "cost <= min(limits.max_entry, equity / 10)",
        'proceeds - (fee + FEE_CAP) * unit_fee >= debit * D(".95")',
        'max_mark = principal * min(D(1), rate) * D(".97")',
        'net_exit = min(worst, max_mark, proceeds) - FEE_CAP * unit_fee',
        'require(net_exit > cost * D(".85")',
    )), "admission comparison")
    require(a.index("debit = _amount(plan.amount, view, usdc)") < a.index("reservation = await rent_for"),
            "reservation precedes measurement")
    raw = json.loads(read_checked(TRIAL / "Replay.json", REPLAY))
    design = json.loads(read_checked(TRIAL / "Design.json", raw["seal"]))
    for name in ("Plan.md", "value.py"):
        read_checked(TRIAL / name, design["sources"][name])
    marks = json.loads(read_checked(TRIAL / "Marks.json", design["usd"]))["marks"]
    require(raw["results"]["marks"] == design["usd"], "marks binding")
    require(F(marks["buy"]["price"]) == BUY and F(marks["sell"]["price"]) == SELL, "prices")
    return raw["results"]


def reserve(minimum, cap, price):
    amount = minimum + (FEE + INITIAL_RENT) * price / 1000
    return dict(minimum=minimum, cap=cap, required=amount, fits=amount <= cap,
                max_principal=floor(cap - (amount - minimum)),
                max_sol_usd=F((cap - minimum) * 1000, FEE + INITIAL_RENT))


def locked(accounts, size):
    return {"reuse": (), "target": (RENT[size],), "target_bridge": (RENT[size], RENT[165])}[accounts]


def conversion(p, cut):
    # Cost-only conversion, holding the token market flat. No route or reverse quote is inferred.
    keep = F(10000 - cut, 10000)
    units = floor(p * keep / RATE)
    return floor(units * RATE * keep)


def stop_upper(p, fee, rent):
    return F(97, 100) * p - EXIT > F(85, 100) * (p + (fee + rent) * RATE)


def reverse_required(p, fee):
    return ceil(F(95, 100) * p + (fee + FEE) * RATE)


def row(p, mode, accounts, size):
    cut, fee = CASES[mode]
    deposits = locked(accounts, size)
    rent = sum(deposits)
    rounded = sum(ceil(r * RATE) for r in deposits)
    trial_cost = p + 2 * ceil(fee * RATE) + rounded
    cost = p + (fee + rent) * RATE
    max_cost = (97 * p - 100 * EXIT) / 85
    min_principal = floor((100 * EXIT + 85 * (fee + rent) * RATE) / 12) + 1
    max_principal = floor(CAP - (fee + rent) * RATE)
    limit_lamports = ceil((max_cost - p) / RATE) - 1
    max_fee = min(FEE, floor((CAP - p) / RATE) - rent, limit_lamports - rent)
    ideal = conversion(p, cut)
    screen_fee = ceil(EXIT / 100) * 100  # nearest $0.0001 upward
    screen_required = ceil(F(95, 100) * p + 2 * screen_fee)
    required = reverse_required(p, fee)
    return dict(principal=p, scenario=mode, accounts=accounts, bytes=size, cut_bps_per_side=cut,
                entry_fee_lamports=fee, deposits_lamports=rent,
                trial_budget=trial_cost, trial_budget_fits=trial_cost <= CAP,
                initial_reserve_fits=reserve(MINIMUM, CAP, BUY)["fits"], entry_fee_allowed=0 < fee <= FEE,
                entry_cost_exact=cost, entry_cost_fits=cost <= CAP,
                hard_stop_debit_strictly_below=max_cost, hard_stop_permits=stop_upper(p, fee, rent),
                min_principal_stop=min_principal, max_principal_budget=max_principal,
                max_entry_fee_lamports=max(0, max_fee), max_deposit_lamports=max(0, limit_lamports-fee),
                minimum_sol_lamports_one_slot=fee + rent + 1_000_000 + 3 * FEE,
                reverse_required=required, quote_screen_required=screen_required,
                flat_cost_only_return=ideal, clears_reverse_bound=ideal >= required,
                clears_screen_cost_bound=ideal >= screen_required)


def reconcile(data, rows):
    scenarios = data["scenarios"]
    summary = data["summary"]
    require(summary["modern"] == 1104 and summary["choices"] == 1186 and summary["lead"]["modern"] is True,
            "public counts")
    keys = set(itertools.product(TICKETS, CASES, ACCOUNTS))
    lookup = {(r["principal"], r["scenario"], r["accounts"], r["bytes"]):r for r in rows}
    for s in scenarios:
        key = (s["input"], s["case"], s["accounts"])
        require(key in keys, "one scenario each")
        keys.remove(key)
        count = sum(n * lookup[(*key, size)]["trial_budget_fits"] for n, size in ((1104,170),(82,165)))
        require(count == s["coverage"]["budget_fits"], "budget count")
        lead = s["single"]
        trial = lookup[(*key, 170)]
        require(lead["reserve"] == trial["trial_budget"] and lead["budget"] == trial["trial_budget_fits"],
                "leader budget")
        require(lead["locked"] == sum(ceil(r * RATE) for r in locked(key[2], 170)), "reserved deposits")
        fee = CASES[key[1]][1]
        require(lead["fees"] == ceil(fee * RATE) + ceil(fee * SELL / 1000), "fees at distinct marks")
    require(not keys, "complete scenario grid")
    return len(scenarios)


def make_reports():
    rows = [row(*args) for args in itertools.product(TICKETS, CASES, ACCOUNTS, RENT)]
    comparisons = reconcile(inputs(), rows)
    out = StringIO()
    writer = csv.DictWriter(out, rows[0].keys(), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    report = dict(source_pin=PIN, replay_pin=REPLAY, matched_trial_variants=comparisons, scenarios=len(rows),
                  first_reserve_fits=sum(r["initial_reserve_fits"] for r in rows),
                  fee_permitted=sum(r["entry_fee_allowed"] for r in rows),
                  trial_budget_fits=sum(r["trial_budget_fits"] for r in rows),
                  later_stop_ceiling_fits=sum(r["entry_fee_allowed"] and r["hard_stop_permits"] for r in rows),
                  reserve_examples={"eight_equity_prior_profile":reserve(420000,800000,BUY),
                                    "eight_equity_eight_initial":reserve(400000,800000,BUY),
                                    "widest_possible":reserve(500000,1000000,BUY)},
                  table_sha256=sha256(out.getvalue().encode()).hexdigest())
    return {"Bounds.csv":out.getvalue().encode(),
            "Checks.json":(json.dumps(report, default=str, indent=2, sort_keys=True)+"\n").encode()}


if __name__ == "__main__":
    require(sys.argv[1:] in ([], ["--record"]), "arguments")
    reports = make_reports()
    for name, data in reports.items():
        if sys.argv[1:]:
            with (HERE / name).open("xb") as stream:
                stream.write(data)
        require((HERE / name).read_bytes() == data, name)
    print("36 scenarios matched. All 18 public trial budgets reconciled.")
