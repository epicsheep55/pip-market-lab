"""PIP-612. Offline rate limits for fixed synthetic controls. No live inputs."""
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
FIXED = LAB / "live33/fixed"
FEE = 50_000
FULL = 5_000_000
CAP = 800_000
LOW = 400_000
MATCH = 500_000
CENTS = 100_000  # microdollars per lamport = USD cents per SOL / CENTS
SOURCES = {}


def read(path):
    raw = path.read_bytes()
    SOURCES[path.relative_to(LAB).as_posix()] = sha256(raw).hexdigest()
    return json.loads(raw) if path.suffix == ".json" else raw.decode("utf-8-sig")


def boundaries(p, v, mark, reserve, locked):
    """Bounds in cents per SOL. The strict inequality excludes equality."""
    bounds = {}

    def add(label, room, lamports, strict=False):
        threshold = F(CENTS * room, lamports)
        last = ceil(threshold) - 1 if strict else floor(threshold)
        bounds[label] = dict(limit_cents=str(threshold), strict=strict, last_cent=last)

    add("recovery", v - F(19, 20) * p, 2 * FEE)
    if p == MATCH:
        assert mark is None and reserve == locked
        add("reservation", 620_000 - p, reserve + FEE)
    else:
        assert 0 <= locked <= reserve <= FULL and mark is not None
        add("floor", CAP - LOW, FULL + FEE)
        add("size", CAP - p, reserve + FEE)
        add("entry", CAP - p, locked + FEE)
        # min(mark, 97% of principal, gross minimum) minus the exit fee
        # must be strictly above 85% of the entry, including tied-up rent.
        worst = min(mark, F(97, 100) * p, v)
        add("opening", 20 * worst - 17 * p, 37 * FEE + 17 * locked, True)
    return bounds


def case(p, v, mark, reserve, n, deposit):
    locked = n * deposit
    native = p != MATCH
    bounds = boundaries(p, v, mark, reserve, locked)
    last = min(b["last_cent"] for b in bounds.values())
    blocks = [key for key, b in bounds.items() if b["last_cent"] == last]
    assert len(blocks) == 1 and last > 0

    def failed(c):
        unit = F(c, CENTS)
        fee = unit * FEE
        debit = p + fee + locked * unit
        reasons = []
        if v - 2 * fee < p * F(19, 20):
            reasons.append("recovery")
        if native:
            broad = floor(CAP - (FEE + FULL) * unit)
            if broad < LOW:
                reasons.append("floor")
            if broad < p and floor(CAP - (FEE + reserve) * unit) < p:
                reasons.append("size")
            if debit > CAP:
                reasons.append("entry")
            if min(mark, p * F(97, 100), v) - fee <= debit * F(17, 20):
                reasons.append("opening")
        elif p + (FEE + reserve) * unit > 620_000:
            reasons.append("reservation")
        return reasons

    assert failed(last) == [] and failed(last + 1) == blocks
    unit = F(6000, CENTS)
    net = v - 2 * FEE * unit
    unavailable = p + locked * unit - net
    assert unavailable > 0
    at_60 = dict(failed=failed(6000), entry_including_locked=str(p + (FEE + locked) * unit),
                 net_before_setup=int(net), unavailable_vs_principal=str(unavailable),
                 locked=str(locked * unit), gross_for_cash=ceil(p + (2 * FEE + locked) * unit))
    return dict(principal=p, deposits=n, reserve_lamports=reserve, locked_lamports=locked,
                gross_minimum_or_bound=v, ticket="native_build_fixture" if native else "study_order_static_upper",
                gates=bounds, last_cent=last, next_cent_fails=blocks[0], at_60_usd=at_60)


def decision():
    read(HERE / "Plan.md")
    read(HERE / "decision.py")
    read(LAB / "pulse33/operator/later/MarketStep.md")
    read(FIXED / "operator/native/Registered.md")
    code = read(FIXED / "operator/trial04/live/admission.py")
    assert 'net_exit > cost * D(".85")' in code and 'equity / 10' in code
    limits = read(FIXED / "operator/trial04/live/preflight.py")
    assert "FEE_CAP = 50_000" in limits and "RENT_CAP = 5_000_000" in limits
    rents = read(LAB / "progress50/steps/size/Rents.json")["records"]
    deposit, = [r["lamports"] for r in rents if r["size"] == 165]
    assert deposit == 754_475
    old = read(FIXED / "robustness/eight/Result.json")
    upper, = {r["static_max_minimum_if_74"] for r in old["static"] if r["principal"] == MATCH}
    assert upper == 496_300 and old["measured_pairs"] == 0
    examples = read(FIXED / "costs/eight/public/Examples.json")
    models = read(FIXED / "operator/native/Outcome.json")
    assert not models["authority"] and models["actual_profit"] is None
    assert models["market_observations"] == models["qualifying_sales"] == 0
    rows = []
    for p, key in ((400_000, "small"), (MATCH, None), (600_000, "middle")):
        if key is not None:
            q = examples[key]
            assert q["amount"] == p and q["buy_min"] == q["sell_in"] and q["bound"] is True
            assert q["usdc_usd"] == q["spot_usd"] == "1" and q["token_decimals"] == 6
            assert q["reserve"] == 2 * deposit and q["rent"] == deposit
            mark = q["buy_min"]
            v = q["sell_min"]
            assert mark == p - p * 75 // 10_000 and v == mark - mark * 75 // 10_000
        else:
            mark, v = None, upper
        for n in (0, 1, 2):
            reserve = n * deposit if key is None else q["reserve"]
            rows.append(case(p, v, mark, reserve, n, deposit))
    independent = read(HERE / "falsifier/Maxima.json")
    expected = [[r["principal"] // 10_000, r["deposits"], r["last_cent"],
                 r["next_cent_fails"]] for r in rows]
    assert independent["rows"] == expected and independent["authority"] is False
    # Reconcile the controls by input. Avoid importing or running the earlier lab.
    frontier = read(HERE / "frontier/Frontier.json")
    f = {r["input"]: r for r in frontier["rows"]}
    challenge = read(HERE / "falsifier/Outcome.json")
    stress = read(HERE / "sensitivity/v2/Results.json")
    checklist = read(HERE / "evidence/Checklist.json")
    assert checklist["status"] == "incomplete"
    assert frontier["actual_fee"] is stress["actual_cost"] is challenge["observed_fees"] is None
    for r in rows:
        p, count = r["principal"], r["deposits"]
        base = r["at_60_usd"]
        control = f[p]["ceiling_costs"][count]
        assert base["gross_for_cash"] == control["gross_cash_needed"]
        assert base["entry_including_locked"] == control["entry_debit_exact_micro_usd"]
        m = f[p]["methods"]
        slot = m["Order"]["static_upper"] if p == MATCH else m["Build"]["flat"]
        assert r["gross_minimum_or_bound"] == slot["gross_minimum"]
        assert base["net_before_setup"] == slot["after_ceiling_fees_before_rent"]
        tests = stress["cases"][str(p)]["gross_minimum_targets"]["1"]["same_mark_both_legs"]
        assert tests["ceiling"]["recover95_no_setup"] == p * 95 // 100 + 6000
        assert tests["reference"]["recover95_no_setup"] == p * 95 // 100 + 40000
        if count <= 1:
            assert base["gross_for_cash"] == tests["ceiling"][["restore_no_setup", "restore_one_locked"][count]]
        if p == 600_000:
            label = ("no_new_deposit", "one", "two")[count]
            cmp = challenge["native_60"]["Build"]["scenarios"][label]
            assert F(cmp["cash_delta"]) == -F(base["unavailable_vs_principal"])
            assert cmp["opening_ok"] == ("opening" not in base["failed"])
            pair = models["results"]["Build"]["pair"]
            assert pair["entry"]["quote"]["minimum"] == pair["sale"]["amount"] == examples["middle"]["buy_min"]
            assert pair["sale"]["quote"]["minimum"] == r["gross_minimum_or_bound"]
    assert f[CAP]["balance_raw_at_measured_reserve_if_target"] == 706_463
    assert all(not a["entry_cap_ok"]["balance"] for a in f[CAP]["ceiling_costs"])
    assert f[CAP]["balance_tier_on_reduced_feed"] is False
    # A separate favorable common-mark ceiling relaxes the static assumption.
    # Even this outer bound with one deposit leaves less spendable cash.
    favorable = {}
    for p, item in f.items():
        band = p * 103 * 103 // 10_000
        gross = band - band * 74 // 10_000
        assert gross == item["methods"]["Order"]["two_band_upper"]["gross_minimum"]
        room = F(gross - p) - deposit * F(3, 50)
        assert room < 0
        favorable[str(p)] = {"optimistic_74_gross_upper": gross,
                             "cash_shortfall_one_deposit_fee_waiver": str(-room),
                             "cash_shortfall_one_deposit_two_ceiling_fees": str(6000 - room)}
    historic = read(FIXED / "operator/sixty/Result.json")
    note = read(FIXED / "operator/sixty/Report.md")
    assert "569,188 micro-USDC" in note and "3.6345%" in note and historic["availability"] == [0, 3]
    assert historic["actual_trades"] == 0 and historic["roi"] is None
    return dict(case_id="PIP-612", status="conditional_cost_limits_only", date_utc="2026-12-30",
                units="Micro-USD at par unless marked. Rational strings are exact. SOL rates are integer US cents.",
                fee_each_lamports=FEE, full_provision_lamports=FULL, deposit_lamports=deposit,
                profile_caps={"study_exact_500000":620000,"native_balance":CAP},
                rate_bounds=rows, matching_independent_boundaries=len(rows),
                excluded_800000={"reason":"any_positive_entry_cost_exceeds_cap",
                                 "public_large_buyer_evidence":False, "illustrative_resized_amount":706463,
                                 "payoff_for_resized_amount":None},
                optimistic_control_only=favorable,
                closed_rejected_600000={"verified_pairs":0,"attempts":3,"rejected_reverse":569188,
                                        "best_case_95_gap_before_fees":570000-569188, "obtainable_proceeds":None},
                actual_fee=None, actual_setup=None, actual_profit=None, new_market_observations=0,
                qualifying_sales=0, market_credit=0, live_authority=False,
                sources_sha256_relative_to_lab=dict(sorted(SOURCES.items())))


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Requires Python 3.12 -B -I -S without optimization")
    data = decision()
    encoded = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode()
    target = HERE / "Decision.json"
    if sys.argv[1:] == ["record"]:
        with target.open("xb") as handle:
            handle.write(encoded)
    elif sys.argv[1:]:
        raise SystemExit("No arguments for verification")
    assert target.read_bytes() == encoded
    print("Matched all nine rate limits and first failed cents.")
    for r in data["rate_bounds"]:
        print(r["principal"], r["deposits"], r["last_cent"], r["next_cent_fails"])
