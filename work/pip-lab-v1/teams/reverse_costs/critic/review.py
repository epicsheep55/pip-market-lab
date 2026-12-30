"""PIP-181. Independent arithmetic using only sealed, anonymous published summaries."""
from fractions import Fraction as F
from hashlib import sha256
import json
from math import ceil, floor
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
INPUTS = HERE / "Inputs.json"
PLAN_HASH = "7dc8ff7ae177f5bcb4294be05d64a307471fbfb20712f9c5b8053958da417f43"
BASE = 1_000_000_000


def check(ok, why):
    if not ok:
        raise ValueError(why)


def load():
    check(sha256(INPUTS.read_bytes()).hexdigest() == PLAN_HASH, "numeric seal")
    config = json.loads(INPUTS.read_bytes())
    for name, digest in config["sha256"].items():
        check(sha256((HERE / name).read_bytes()).hexdigest() == digest, name)
    source = json.loads((HERE / "../../creative_pools/Supplement.json").read_bytes())
    return config, source["results"]


def ceiling_receipt(p, fee):
    return ceil(F(95 * p, 100)) + 2 * fee


def first_stop_clearance(p, fee, locked):
    """Smallest whole gross, strictly above 85% of opening debit after a sale fee."""
    return floor(F(85, 100) * (p + fee + locked) + fee) + 1


def sale_only_bounds(receipt, reduction=75):
    """Integer outputs if the last reduction alone were set to zero."""
    check(type(receipt) is int and receipt > 0, "priced gross receipt needed")
    check(type(reduction) is int and 0 <= reduction < 10_000, "invalid reduction")
    scale = F(10_000, 10_000 - reduction)
    return floor(receipt * scale), ceil((receipt + 1) * scale) - 1


def margin(p, fee, locked, percent=97):
    return F(percent * p, 100) - fee - F(85, 100) * (p + fee + locked)


def accounts(cfg, mark, p):
    def cost(units):
        return F(units * mark, BASE)

    fee_raw = cost(cfg["allowance_lamports_each_direction"])
    fee = ceil(fee_raw)
    reserve = p + ceil(cost(cfg["preliminary_combined_lamports"]))
    target = cost((170 + 128) * cfg["october_lamports_per_byte"])
    bridge = cost((165 + 128) * cfg["october_lamports_per_byte"])
    cap = cfg["cap_usd_millionths"]
    cutoff = floor(F((cap - p) * BASE, cfg["preliminary_combined_lamports"]))
    details = {}
    for name, charges in (("existing", ()), ("target", (target,)), ("bridge", (bridge,)),
                          ("both", (target, bridge))):
        locked = sum(ceil(value) for value in charges)
        unrounded = sum(charges, F(0))
        debit = p + fee + locked
        funding = debit + fee
        stop_margin = margin(p, fee, locked)
        exact_margin = margin(p, fee_raw, unrounded)
        first = first_stop_clearance(p, fee, locked)
        check(100 * (first - fee - 1) <= 85 * debit < 100 * (first - fee), "strict edge")
        check((p + 2 * fee_raw + unrounded <= cap) == (funding <= cap), "funding sign change")
        check((exact_margin > 0) == (stop_margin > 0), "stop sign change")
        details[name] = dict(
            locked=locked, debit=debit, funding=funding, fits=funding <= cap,
            funding_exact_fraction=str(p + 2 * fee_raw + unrounded),
            min_net_strict_stop=first - fee, min_gross_strict_stop=first,
            min_gross_strict_stop_exact=first_stop_clearance(p, fee_raw, unrounded),
            clears_initial_stop=stop_margin > 0, clears_at_par=margin(p, fee, locked, 100) > 0,
            stop_margin_fraction=str(stop_margin), exact_stop_margin_fraction=str(exact_margin),
            spendable_breakeven_gross=funding,
        )
    return dict(
        principal=p, preliminary=reserve, preliminary_fits=reserve <= cap,
        last_mark_passing_preliminary=cutoff, network_each=fee, network_exact_fraction=str(fee_raw),
        minimum_95_gross=ceiling_receipt(p, fee), profiles=details,
    )


def interval(cfg, label, released):
    mark = cfg["mark_usd_millionths"][label]
    minimum, requested = (accounts(cfg, mark, p) for p in (400_000, 620_000))
    p = requested["principal"]
    fee = requested["network_each"]
    floor95 = requested["minimum_95_gross"]
    profiles = requested["profiles"]
    check(not minimum["preliminary_fits"] and not requested["preliminary_fits"], "preliminary")
    october, = [r for r in released["dated"] if r["rate"] == cfg["october_lamports_per_byte"]]
    check(october["provisional_admitted"] == october["hypothetical_fits"] == 0, "October decisions")
    check([x["rank"] for x in october["attempts"]] == [1, 2, 3], "attempt coverage")
    for a in october["attempts"]:
        check(a["bridge_needed"] is True and a["estimate_fits"] is False, "refusal created bridge")
        check(a["reserve"] == profiles["both"]["funding"], "new-account estimate")
        check(a["target_only_reserve"] == profiles["target"]["funding"], "target estimate")
        check(a["target"] == profiles["target"]["locked"], "target lock")
        check(a["bridge_if_new"] == profiles["bridge"]["locked"], "bridge lock")

    expected = {(rank, bps) for rank in (1, 2, 3) for bps in (75, 150)}
    rows = released["immediate"]
    check(len(rows) == len(expected) and {(r["rank"], r["haircut_bps"]) for r in rows} == expected,
          "missing or duplicate immediate row")
    historical = []
    hypothetical = []
    for r in rows:
        check(floor95 == r["minimum"], "95 percent")
        check(r["rounded_screen"] == 599_600, "separate previously published rounded screen")
        for mode in ("unchanged", "post_buy"):
            s = r[mode]
            check(s["state"] == "priced" and type(s["receipt"]) is int, "unpriced")
            y = s["receipt"]
            change = y - p - fee - fee
            check(s["reuse_change"] == change, "network accounting")
            check(s["meets_floor"] is (y >= floor95), "floor")
            check(s["meets_rounded"] is (y >= r["rounded_screen"]), "rounded")
            historical.append(dict(rank=r["rank"], treatment=mode, conversion_bp=r["haircut_bps"],
                                   gross=y, after_fees=y - fee - fee, reuse_change=change,
                                   excess_vs_95=y - floor95, excess_vs_rounded=y - r["rounded_screen"]))
            if r["haircut_bps"] == 75:
                low, high = sale_only_bounds(y)
                hypothetical.append(dict(
                    rank=r["rank"], treatment=mode, gross_low=low, gross_high=high,
                    minimum_margin_vs_95=low-floor95, maximum_reuse_change=high-p-2*fee,
                    floor_status="pass" if low >= floor95 else "fail" if high < floor95 else "ambiguous",
                ))
    return dict(mark=mark, minimum_arithmetic=minimum, request=requested, published=historical,
                zero_sale_reduction_only=hypothetical)


def build():
    cfg, data = load()
    results = {label: interval(cfg, label, data[label]) for label in ("opening", "late")}
    released = [r for period in results.values() for r in period["published"]]
    controls = [r for period in results.values() for r in period["zero_sale_reduction_only"]]
    return dict(
        question="PIP-181 / 15 October 2026 / retrospective pricing arithmetic",
        unit="millionths of USD, including fractions where stated",
        inputs_sha256=PLAN_HASH, script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
        distinct_selections=6, verified_new_account_rejections=6,
        published_reversals=len(released),
        published_floor_passes=sum(r["excess_vs_95"] >= 0 for r in released),
        favorable_controls=len(controls),
        favorable_numeric_passes=sum(r["floor_status"] == "pass" for r in controls),
        least_favorable_margin=min(r["minimum_margin_vs_95"] for r in controls),
        best_possible_reuse_change=max(r["maximum_reuse_change"] for r in controls),
        guaranteed_reverse_minimum=None, confirmed_trades=None, results=results,
    )


if __name__ == "__main__":
    check(sys.argv[1:] in ([], ["--record"]), "arguments")
    report = build()
    output = (json.dumps(report, indent=2) + "\n").encode()
    path = HERE / "Review.json"
    if sys.argv[1:]:
        with path.open("xb") as file:
            file.write(output)
    check(path.read_bytes() == output, "retain original receipt and investigate")
    print("Matched 6 dated attempts, 24 published reversals and 12 sale-only sensitivities.")
