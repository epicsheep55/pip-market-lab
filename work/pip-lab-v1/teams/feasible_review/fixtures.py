"""PIP-67. Offline integer examples. Reads only the fixed prior source receipt and public code text."""
import csv
from hashlib import sha256
from io import StringIO
import itertools
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
PRIOR = "961e3e4164d6badc14fcef104fa1989325802165effefad55ba171992979bde0"
RATES = (9995, 10000, 10005)
TARGETS = (420000, 620000, 820000)
RENT = {165:754475, 170:767350}
SCENARIOS = ("none", "target", "both")
MODES = ("full_only", "measured_if_cut")
# Dollar scale is 10^-10. One micro-USDC at par is 10,000 of these units.
PAR = 10000
LAMPORT = 600
FEE = 50000 * LAMPORT
LIMIT = 820000 * PAR
FLOOR = 420000 * PAR
FULL = 5000000


def check(ok):
    if not ok:
        raise ValueError("fixed example mismatch")


def div_up(n, d):
    return (n + d - 1) // d


def verify_sources():
    pin = (HERE.parent / "venue_fit/Sources.json").read_bytes()
    check(sha256(pin).hexdigest() == PRIOR)
    files = json.loads(pin)["files"]
    for name in ("core/limits","core/models","agents/trade","agents/proof","live/admission",
                 "live/routes","live/exchange","live/preflight","live/tokens","data/entry_quotes"):
        rel = "outputs/crypto_consensus/" + name + ".py"
        path = ROOT / rel
        check(path == path.resolve() and not path.is_symlink())
        check(sha256(path.read_bytes()).hexdigest() == files[rel])


def calculate(target, rate, size, mode, setup):
    check(target in TARGETS and rate in RATES and size in RENT and mode in MODES)
    lo, hi = min(PAR, rate), max(PAR, rate)
    floor_raw = div_up(FLOOR, lo)
    check(floor_raw * hi + FEE + FULL * LAMPORT <= LIMIT)
    goal = target * PAR // rate
    first_cap = (LIMIT - FEE - FULL * LAMPORT) // hi
    first = min(first_cap, max(goal, floor_raw))
    use_measurement = mode == "measured_if_cut" and target * PAR >= (first + 1) * rate
    both = RENT[size] + RENT[165]
    reservation = both if use_measurement else FULL
    limit_raw = (LIMIT - FEE - reservation * LAMPORT) // hi
    raw = min(limit_raw, max(floor_raw, goal))
    paid = {"none":0, "target":RENT[size], "both":both, "bridge_only":RENT[165]}[setup]
    debit = raw * hi
    resized = raw * lo
    cost = debit + FEE + paid * LAMPORT
    check(FLOOR <= raw * PAR <= LIMIT and FLOOR <= resized <= LIMIT and cost <= LIMIT)
    # The screen is tied to target micro-USDC, possibly with a bound settlement rate.
    screen_par = div_up(95 * target * PAR + 200 * FEE, 100 * PAR)
    screen_bound = div_up(95 * target * hi + 200 * FEE, 100 * lo)
    reverse95 = div_up(95 * debit + 200 * FEE, 100 * lo)
    # Equality fails for each member of the minimum used by the opening stop.
    stop_rhs = 85 * cost + 100 * FEE
    reverse_stop = stop_rhs // (100 * lo) + 1
    mark_space = 97 * resized - stop_rhs
    max_rent = (97 * resized - 100 * FEE - 85 * (debit + FEE) - 1) // (85 * LAMPORT)
    feasible = mark_space > 0
    check(feasible == (paid <= max_rent))
    return dict(target_micro=target, usd_per_usdc_1e4=rate, target_bytes=size, sizing=mode, created=setup,
                floor_raw=floor_raw, converted_target_raw=goal, initial_raw=first,
                measured=int(use_measurement), reserve_lamports=reservation, final_raw=raw,
                changed_from_screen=int(raw != target), actual_deposit_lamports=paid,
                low_principal_1e10=resized, debit_1e10=debit, total_cost_1e10=cost,
                screen_par_min_raw=screen_par, screen_bound_min_raw=screen_bound,
                reverse_95_min_raw=reverse95, reverse_stop_min_raw=reverse_stop,
                independent_mark_must_exceed_1e12=stop_rhs, mark_margin_1e12=mark_space,
                stop_deposit_max_lamports=max_rent,
                necessary_reverse_raw=max(reverse95, reverse_stop) if feasible else "",
                upper_mark_permits=int(feasible))


def matrix(accounts):
    return [calculate(*args) for args in itertools.product(TARGETS, RATES, RENT, MODES, accounts)]


def table(rows):
    out = StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


def reports():
    verify_sources()
    main = matrix(SCENARIOS)
    bridge = matrix(("bridge_only",))
    summary = {"previous_source_pin":PRIOR}
    files = {}
    for name, rows in (("Main.csv",main), ("Bridge-only.csv",bridge)):
        files[name] = table(rows)
        summary[name] = {
            "rows":len(rows),
            "upper_mark_permits":sum(r["upper_mark_permits"] for r in rows),
            "different_amount_from_screen":sum(r["changed_from_screen"] for r in rows),
            "measurement_used":sum(r["measured"] for r in rows),
            "strict_stop_requires_larger_reverse":sum(
                bool(r["upper_mark_permits"]) and r["reverse_stop_min_raw"] > r["reverse_95_min_raw"] for r in rows),
            "sha256":sha256(files[name]).hexdigest(),
        }
    files["Checks.json"] = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode()
    return files


if __name__ == "__main__":
    check(sys.argv[1:] in ([], ["--record"]))
    for name, payload in reports().items():
        path = HERE / name
        if sys.argv[1:]:
            with path.open("xb") as handle:
                handle.write(payload)
        check(path.read_bytes() == payload)
    print("Checked 108 main examples, 36 bridge-only controls and ten source digests.")
