"""Rebuild synthetic cost limits from sealed offline research. Python 3.12."""
import hashlib
import json
import sys
from fractions import Fraction as F
from math import ceil, floor
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
FIXED = "live33/fixed/"
PINS = {
    "live33/readiness/Review.md": "15e674e96c6f05704473bba1bc12032e0ffdd4fa14512b719c08e291c2546b1c",
    FIXED+"ideas/eight/lead/Result.json": "0eb588894d1e931b593b71b3873a391cf76a2ef4c8556be2dbf0c3c6626b1830",
    FIXED+"ideas/eight/native/Review.md": "acc85ea75978915411e082b999ad34c4b8d1609b4b54e3fe96dfa622364a385b",
    FIXED+"costs/next/row.py": "d0b376c4df3c8c66daace372b51030ecaea61420f1ea68f979d0107143b481d4",
    FIXED+"costs/eight/public/project.py": "3dafb55cb041e4d7252948503a7f4b1211d9d330197cac2c3110cbe3817e3adc",
    FIXED+"costs/eight/model.py": "a997939e784a3dc2563e421c0ddee78064785ed2bfbf45e8bfaf669ca2d77f33",
    FIXED+"costs/eight/public/Result.json": "b856bdcc99db7234ed4894279c0e9f31d5894a7c2f33347b91a5d5f9289672f0",
    FIXED+"robustness/eight/Result.json": "8cd055644dc11742d027f0430ece39c13866fc261f82a7831ad440eea0fe0697",
    FIXED+"robustness/eight/Review.md": "cdeab4931c046a58982e7c7dde945225a26194f72d6f7257efc007259e810768",
    FIXED+"operator/native/Outcome.json": "293dfd2ca8912abfff67e25c0472eeed031f1a01f4df56d0519fd87488c1f40d",
    "pulse33/operator/later/MarketStep.md": "f007019bee5a6ca5cd4d7347a39405548ce946bba25f0bc03f5c44584e5b3bc3",
}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def sources():
    data = {}
    for path, pin in PINS.items():
        raw = (LAB / path).read_bytes()
        if sha(raw) != pin:
            raise ValueError(f"Source changed: {path}")
        if path.endswith(".json"):
            data[path.removeprefix(FIXED)] = json.loads(raw, parse_float=F)
    return data

ORDERS = (400_000, 500_000, 600_000, 800_000)
U = F(60, 1000)                 # microdollars per lamport
FEE, MAX_RENT = 50_000, 5_000_000
DEPOSIT = 754_475
RENTS = (0, DEPOSIT, 2 * DEPOSIT)
CAPS = {"research": 620_000, "balance": 800_000}
REC, STOP, MARK = F(19, 20), F(17, 20), F(97, 100)

def quote(n, bp):
    return ceil(F(n*(10_000-bp), 10_000))

def cutoff(limit, predicate):
    """Treat an empty set differently from a zero-only bound."""
    if limit < 0:
        assert not predicate(0)
        return None
    assert predicate(limit) and not predicate(limit+1)
    return limit

def checks(p, v, cap, f, r, require_cash):
    """Direct inequalities in 1/50 of a microdollar, independent of solving."""
    a, b = p*50, v*50
    debit = a + 3*(f+r)
    mark = min(b, a*97//100)
    return (0 <= f <= 50_000 and 0 <= r <= 5_000_000 and debit <= 50*cap
            and 20*(b-6*f) >= 19*a and 20*(mark-3*f) > 17*debit
            and (not require_cash or b-3*f >= debit))

def fee_max(p, v, cap, rent, cash):
    """Largest equal network fee in lamports at the given locked amount."""
    mark = min(MARK*p, v)
    limits = [FEE, floor((v-REC*p)/(2*U)), floor((cap-p)/U)-rent,
              ceil((mark-STOP*(p+rent*U))/((1+STOP)*U))-1]
    if cash:
        limits.append(floor((v-p-rent*U)/(2*U)))
    return cutoff(min(limits), lambda f: checks(p, v, cap, f, rent, cash))

def rent_max(p, v, cap, cash):
    """Largest locked rent at the network ceiling, before source eligibility."""
    mark = min(MARK*p, v)
    limits = [MAX_RENT, floor((cap-p)/U)-FEE,
              ceil(((mark-FEE*U)/STOP-p)/U)-FEE-1]
    if v-2*FEE*U < REC*p:
        limits.append(-1)
    if cash:
        limits.append(floor((v-p)/U)-2*FEE)
    return cutoff(min(limits), lambda r: checks(p, v, cap, FEE, r, cash))

def scenario(p, v):
    costs = {
        "gross_minimum": v,
        "combined_fee_budget_95_before_rent": int(v-REC*p),
        "combined_fee_plus_rent_budget_cash_signed": v-p,
        "after_ceiling_fees_before_rent": int(v-2*FEE*U),
        "reference_95_by_each_micro_usd": {
            str(g): v >= REC*p + 2*g for g in ([20000, 30000] if p <= 500000 else [20000])
        },
        "frontiers": {},
    }
    for label, cap in CAPS.items():
        costs["frontiers"][label] = dict(
            rent_max_at_ceiling_lamports=rent_max(p, v, cap, False),
            rent_max_with_cash_at_ceiling_lamports=rent_max(p, v, cap, True),
            equal_fee_max_by_rent_lamports=[
                dict(rent=r, guards=fee_max(p, v, cap, r, False),
                     guards_and_cash=fee_max(p, v, cap, r, True)) for r in RENTS])
    return costs

def one_size(p):
    full = floor(CAPS["balance"] - (FEE+MAX_RENT)*U)
    assert full >= ORDERS[0]
    provision = 2*DEPOSIT
    first = min(p, full)
    sized = min(p, floor(CAPS["balance"] - (FEE+provision)*U)) if first < p else first
    opening = ceil(((MARK*p-FEE*U)/STOP-p)/U)-FEE-1
    assert 20*(97*p//100*50-3*FEE)>17*(50*p+3*(FEE+opening))
    assert 20*(97*p//100*50-3*FEE)<=17*(50*p+3*(FEE+opening+1))
    out = dict(
        input=p, research_exact_size=(p == 500000),
        balance_nominal_tier=(p in (400000,600000,800000)),
        balance_tier_on_reduced_feed=(p in (400000,600000)),
        fixed_8_equity_ok=False, reference_initial_estimate_pass=False,
        balance_preliminary_raw_if_target=first,
        balance_raw_at_measured_reserve_if_target=sized,
        balance_sizing_matches_if_target=(sized == p),
        cap_room_lamports_at_ceiling_signed={k: floor((cap-p)/U)-FEE for k,cap in CAPS.items()},
        opening_room_lamports_at_ceiling=opening,
        recovery_needed_at_ceiling=ceil(REC*p+2*FEE*U),
        reference_estimates=[
            {"each_micro_usd": g, "recovery_needed": ceil(REC*p+2*g),
             "cash_needed_no_deposit": p+2*g,
             "entry_room_signed": {k: cap-p-g for k,cap in CAPS.items()}}
            for g in ([20_000,30_000] if p <= 500_000 else [20_000])],
        ceiling_costs=[
            {"rent_lamports": r, "entry_debit_exact_micro_usd": str(p+(FEE+r)*U),
             "gross_cash_needed": ceil(p+(2*FEE+r)*U),
             "opening_ok_assuming_mark_cap": r <= opening,
             "entry_cap_ok": {k: p+(FEE+r)*U <= cap for k, cap in CAPS.items()}}
            for r in RENTS],
        methods={})
    for method,bp in (("Order",74),("Build",75)):
        lot = quote(p,bp)
        flat = quote(lot,bp)
        static = quote(p,bp)
        best = quote(p*103*103//10000,bp)
        assert MARK*p <= flat <= static <= p < best
        out["methods"][method] = dict(
            reported_bps_each=bp, flat_lot=lot,
            flat=scenario(p,flat), static_upper=scenario(p,static),
            two_band_upper=scenario(p,best))
    return out

def reconciliation(rows, data):
    lookup = {row["input"]:row for row in rows}
    plans = data["ideas/eight/lead/Result.json"]
    assert plans["synthetic"] and plans["entry_cap_micro"] == CAPS["research"]
    assert plans["target_lamports"] == DEPOSIT and F(plans["sol_usd"])/1000 == U
    assert plans["usdc_usd"] == "1"
    for case in plans["cases"].values():
        for key in ("fixed/eight", "balance_no_pause/eight"):
            old = case["plans"][key]
            assert old["equity_micro"] == 8_000_000 and old["cash_micro"] == 7_400_000
            assert old["floor_ok"] == (key != "fixed/eight")
            assert old["estimated_round_trip_ok"] is False
            assert old["gas_micro"] in [e["each_micro_usd"] for e in lookup[old["amount_raw"]]["reference_estimates"]]
    controls = data["robustness/eight/Result.json"]["static"]
    assert len(controls) == 5
    for old in controls:
        row = lookup[old["principal"]]
        bound = row["methods"]["Order"]["static_upper"]
        assert bound["gross_minimum"] == old["static_max_minimum_if_74"]
        assert bound["combined_fee_budget_95_before_rent"] == old["max_combined_cost_95_if_74"]
        ref = next(e for e in row["reference_estimates"] if e["each_micro_usd"] == old["allowance_each"])
        assert ref["entry_room_signed"]["research"] == old["cap_setup_room"]
        assert ref["recovery_needed"] - bound["gross_minimum"] == old["missing_for_95_if_74"]
    for key,p,idx in (("small",400000,1), ("middle",600000,1), ("bridge",600000,2)):
        proj = data["costs/eight/public/Result.json"]["projections"][key]
        old = proj["ceiling"]
        row = lookup[p]
        assert row["cap_room_lamports_at_ceiling_signed"]["balance"] == old["room_lamports"]
        assert row["opening_room_lamports_at_ceiling"] == old["opening_room_lamports"]
        assert row["ceiling_costs"][idx]["gross_cash_needed"] == old["need_cash"]
        assert row["balance_raw_at_measured_reserve_if_target"] == proj["sizing"]["raw"]
        assert row["recovery_needed_at_ceiling"] == old["need95"]
    pairs = [c for c in data["operator/native/Outcome.json"]["cases"] if c["outcome"] == "synthetic_complete"]
    assert len(pairs) == 2 and {c["method"] for c in pairs} == {"Order","Build"}
    for c in pairs:
        model = lookup[c["amount"]]["methods"][c["method"]]
        buy, sell = c["templates"]
        assert not c["observed"] and c["amount"] == 600000
        assert buy["minimum"] == sell["input"] == model["flat_lot"]
        assert sell["minimum"] == model["flat"]["gross_minimum"]
        assert c["reported_bps"] == [model["reported_bps_each"]]*2
    return dict(saved_static_rows=5, saved_native_pairs=2, saved_setup_cases=3,
                saved_eight_dollar_plans=2*len(plans["cases"]),
                fee_and_rent_cutoffs=4*2*3*2*(2+2*3))

def build():
    data = sources()
    rows = [one_size(n) for n in ORDERS]
    return dict(
        study="sprint50/cost/frontier", frozen_utc_date="2026-12-30",
        code_sha256=sha(Path(__file__).read_bytes()), plan_sha256=sha((HERE/"Plan.md").read_bytes()),
        sources_sha256=PINS, checks=reconciliation(rows,data),
        units="micro-USDC at par or micro-USD unless explicitly lamports, bps or raw token units",
        basis=dict(equity=8_000_000,free=7_400_000,sol_usd=60,usdc_usd=1,entry_caps=CAPS,
                   one_deposit_lamports=DEPOSIT,illustrative_reserve_lamports=2*DEPOSIT,
                   full_reserve_lamports=MAX_RENT,per_leg_fee_ceiling_lamports=FEE,
                   fee_each_at_ceiling_micro_usd=int(FEE*U),refund=0,extra_exit_setup=0),
        interpretation=[
            "All cross-size calculations are mathematical controls, independent of enrollment.",
            "Research only accepts the exact 500000 Order at 74 bps. BALANCE has no 500000 nominal tier.",
            "Guards combine cap, pre-rent recovery and a separate opening stress. The latter is not an extra study milestone.",
            "A null cutoff admits no nonnegative value. A zero cutoff only admits zero, a hypothetical waiver.",
            "Fee maxima include the 50000 ceiling. Rent maxima include the 5000000 ceiling, before any narrower provision.",
            "A reverse price is never booked. No release or additional exit setup is assumed.",
            "Upper bounds permit the full entry lot. The flat illustration instead applies two rounded minima.",
            "Two-band bounds use one common mark and may exceed the static no-arbitrage bound.",
            "Research and native limits are shown in parallel. No result changes a planner, funding or risk refusal."],
        rows=rows, actual_fee=None, actual_rent=None, actual_profit=None, authority=False,
        new_market_observations=0, qualifying_paper_sales=0)

if __name__ == "__main__":
    if sys.version_info[:2] != (3,12) or not __debug__:
        raise SystemExit("Use Python 3.12 without optimization")
    output = HERE/"Frontier.json"
    raw = (json.dumps(build(), indent=2, sort_keys=True)+"\n").encode("utf-8")
    if sys.argv[1:] == ["write"]:
        with output.open("xb") as f:
            f.write(raw)
    elif sys.argv[1:] != ["verify"]:
        raise SystemExit("Expected write (once) or verify")
    if output.read_bytes() != raw:
        raise SystemExit("Saved output differs")
    print("Verified", sha(raw), json.loads(raw)["checks"])
