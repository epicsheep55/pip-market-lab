"""PIP-408, Python 3.12 -B -I -S. No CLI inputs, writes or live source reads."""
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PLAN = "037c0a6600afaf0edcd7e1a9833b411afaa9779c8af60ed6b5b7f292ee8024ef"
ROWS = "feb8caee3973f0c3de8a39298deabbee574b8afd88e72ff12deb47aae0813b97"
API = runpy.run_path(str(HERE / "disposition.py"))
fixture, classify, decode, retained = (API[k] for k in ("fixture", "classify", "decode", "retained"))
STATES = ("unavailable", "buy_impact", "sale_impact", "pair_incomplete", "provisional", "admissible")
PRICE = {"input_micro_usdc", "minimum_lot_raw", "minimum_back_micro_usdc"}


def read(path, pinned):
    raw = path.read_bytes()
    assert path.resolve() == path and sha256(raw).hexdigest() == pinned
    return raw


def safe(out, state=None):
    assert out["state"] in STATES and (state is None or state == out["state"])
    assert out["admissible"] is (out["state"] == "admissible")
    assert bool(out["reasons"]) is not out["admissible"]
    assert not (out["trusted"] or out["live_authority"] or out["verified_trades"] or out["official_credit"])
    assert PRICE.intersection(out) == (PRICE if out["admissible"] else set())
    return out


def matched(r):
    return (all(r[k] is True for k in ("dex", "source", "confirmed", "covered", "same_pool", "same_mint"))
            and r["asset"] != r["pool"] and r["migration_at"] is not None
            and 0 <= r["at"] - r["migration_at"] <= 90)


def observed():
    source = HERE.parents[1] / "steps/grouping/Rows.json"
    rows = json.loads(read(source, ROWS), parse_float=Decimal)
    assert [r["i"] for r in rows] == list(range(len(rows)))
    assert all(x["at"] <= y["at"] for x, y in zip(rows, rows[1:]))
    assert all(r["quote"] is r["macro"] is False and r["veto"] is True and
               r["amount"] is r["back"] is None for r in rows)
    classified = [(r, safe(retained(r))) for r in rows]
    def exact(pair):
        return pair[0]["principal"] == 500000
    def early(pair):
        r = pair[0]
        return matched(r) and r["migration"] and r["rug"]
    def group(selected):
        counts = Counter(o["state"] for r, o in selected)
        outcomes = {k: counts[k] for k in STATES}
        assert sum(outcomes.values()) == len(selected)
        return dict(rows=len(selected), markets=len({(r["asset"], r["pool"]) for r, o in selected}),
                    matched=sum(matched(r) for r, o in selected), states=outcomes,
                    safety=sum(r["quote_reason"] == "safety" for r, o in selected),
                    no_recent_sale=sum(r["quote_reason"] == "no_sale" for r, o in selected),
                    sale_skipped=sum("sale_skipped" in o["reasons"] for r, o in selected),
                    sale_impact_route_flag=sum(o["state"] == "sale_impact" and r["route_also"] for r, o in selected),
                    buy_bands=dict(Counter(r["band"] for r, o in selected if o["state"] == "buy_impact")))
    groups = dict(all=group(classified), exact50=group(list(filter(exact, classified))),
                  preliminary=group(list(filter(early, classified))),
                  preliminary50=group([x for x in classified if exact(x) and early(x)]))
    assert groups["preliminary50"]["buy_bands"] == {"1to2": 2, "2to5": 1}
    assert Counter(r["principal"] for r, o in classified if o["state"] == "sale_impact") == {750000: 1, 820000: 1}
    return groups


def worker(name):
    return runpy.run_path(str(HERE / name / "audit.py"))["check"]


def reconcile(groups):
    a, b = worker("cash_cap")(), worker("repeat_asset")()
    for name, g in groups.items():
        source = a["groups"][name]
        assert g["rows"] == source["rows"] and g["matched"] == source["matched"]
        assert g["markets"] == source["distinct_markets"]
        assert not any(source[k] for k in ("quoted", "retained_amount", "retained_back", "retained_raw_lot",
                                         "buy_quote_times", "sale_quote_times"))
        assert source["reasons"].get("safety", 0) == g["safety"]
        assert source["reasons"].get("no_sale", 0) == g["no_recent_sale"]
        assert source["reasons"]["impact"] == g["states"]["buy_impact"] + g["states"]["sale_impact"]
        assert g["states"]["unavailable"] == g["safety"] + g["no_recent_sale"]
    for name, other in (("all", "all_rows"), ("exact50", "exact"), ("preliminary50", "preliminary")):
        g, q = groups[name], b[other]
        assert q["markets"] == g["markets"] and q["rows"] == g["rows"]
        assert q["buy"]["rows"] == g["states"]["buy_impact"] == q["buy_exit_skipped"] == g["sale_skipped"]
        assert q["sale"]["rows"] == g["states"]["sale_impact"] == q["sale_also_route_flag"] == g["sale_impact_route_flag"]
        assert q["impact_inferred_only"] == 0
    return dict(direct_side_reconciled=True, sealed_groups=len(groups), retained_pairs=b["same_row_price_pairs"],
                mixed_side_markets_separate_visits=b["all_rows"]["markets_with_both_sides_on_separate_visits"],
                quantity_and_clocks_present=False)


def synthetic():
    p = fixture()
    raw = json.dumps(p, separators=(",", ":")).encode()
    positive = safe(decode(raw), "admissible")
    assert p["veto"] and not p["macro"] and positive["minimum_lot_raw"] == p["sale"]["input_raw"]
    assert positive["minimum_back_micro_usdc"] == p["sale"]["minimum_raw"]
    # Construct the independent test expectation without reading the candidate.
    receipt = dict(observation=1, asset=1, pool=2, review_ms=1000000, principal=500000,
                   buy_ms=940000, sale_ms=952000, token_units="993", micro_usdc="486374")
    examine = API["examine"]
    assert safe(examine(raw, receipt), "admissible") == positive
    safe(examine(raw), "provisional")
    for key, value in receipt.items():
        updated = value + 1 if type(value) is int else str(int(value) + 1)
        safe(examine(raw, receipt | {key: updated}), "pair_incomplete")
        safe(examine(raw, {k:v for k,v in receipt.items() if k != key}), "pair_incomplete")
    safe(examine(raw, receipt | {"token_units":"992600"}), "pair_incomplete")
    safe(examine(raw, receipt | {"observation":True}), "pair_incomplete")
    cases = {"admissible": positive}
    # Input already rejected, without a sale submission or a complete buy return.
    p.update(sale=None, pair_complete=False, strict_pair=False)
    p["buy"].update(status="impact", impact_pp="-1.0000001", minimum_raw=None, output_raw=None)
    cases["buy_impact"] = safe(classify(p), "buy_impact")
    assert examine(json.dumps(p).encode()) == cases["buy_impact"]
    p["buy"] = None
    cases["unavailable"] = safe(classify(p), "unavailable")
    p = fixture()
    p.update(sale=None, pair_complete=False, strict_pair=False)
    cases["pair_incomplete"] = safe(classify(p), "pair_incomplete")
    p = fixture()
    p["strict_pair"] = False
    cases["provisional"] = safe(classify(p), "provisional")
    p["sale"].update(route_ok=False, status="impact", impact_pp="1.02")
    cases["sale_impact"] = safe(classify(p), "sale_impact")
    assert "sale_route" in cases["sale_impact"]["reasons"] and set(cases) == set(STATES)
    # A superficially close integer floor can be below the 74 bp minimum.
    p = fixture()
    p["sale"]["input_raw"] = p["buy"]["minimum_raw"] = "992"
    assert "buy_quantities" in safe(classify(p), "pair_incomplete")["reasons"]
    p = fixture()
    p["sale"]["minimum_raw"] = "486373"
    assert "sale_quantities" in safe(classify(p), "pair_incomplete")["reasons"]
    for invalid in (raw.replace(b'"principal":', b'"principal":500000,"principal":'),
                    raw.replace(b'"input_raw":', b'"input_\\u0072aw":"1","input_raw":', 1),
                    raw.replace(b'"0.25"', b"NaN"), raw.replace(b'500000', b'500000.0', 1),
                    b"[", b"\xff", b" "*8193, b"["*2000 + b"]"*2000, b""):
        safe(decode(invalid), "unavailable")
    safe(retained(dict(quote_reason="verified", quote=False)), "pair_incomplete")
    safe(retained(dict(quote_reason="verified", quote=True)), "provisional")
    safe(retained(dict(quote_reason="impact", side="unknown", inferred="route_impact")), "unavailable")
    return dict(illustrations={k: v["reasons"] for k, v in cases.items()}, hypothetical_values={
                    k: positive[k] for k in sorted(PRICE)}, original_veto_preserved=True,
                independent_receipt=dict(invented_match=1, without_confirmation_provisional=1,
                                         changed_or_missing_held=2*len(receipt)+2),
                rejected_encodings=9, slippage_shortfalls=2, label_only_controls=3)


def verify():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    read(HERE / "Plan.md", PLAN)
    groups = observed()
    agreement = reconcile(groups)
    projector, examples = worker("setup_cost")(), worker("quote_guard")()
    assert projector["grouping_preserves_rows"] and not examples["admissible"]
    assert not examples["detached"]["matching_lot"]
    checks = {}
    for name in ("exact_units", "fee_room", "lot_floor", "stop_gap", "critic"):
        output = worker(name)(fixture, classify)
        checks[name] = next(output[k] for k in ("checks", "cases", "tests") if k in output)
    assert sum(checks.values()) == 726
    h = sha256()
    for f in sorted([HERE/"Contract.md", HERE/"disposition.py", HERE/"recheck.py",
                     HERE/"Contributions.json", *HERE.glob("*/audit.py")]):
        h.update(f.relative_to(HERE).as_posix().encode() + b"\0" + sha256(f.read_bytes()).digest())
    owners = json.loads((HERE/"Contributions.json").read_bytes())
    assert owners.keys() == {"execution", "cash_cap", "repeat_asset", "setup_cost", "quote_guard", *checks}
    return dict(task="PIP-408", rows_sha256=ROWS, plan_sha256=PLAN, code_and_owners_sha256=h.hexdigest(),
                observations=groups, agreement=agreement, archived_compatible_lots=0, owners=len(owners),
                invented=dict(owner_cases=checks, lead=synthetic()), current_exact_pairs=0, new_quotes=0,
                verified_trades=0, official_credit=0, live_authority=False, scanner_changed=False)


def render():
    return (json.dumps(verify(), indent=2, sort_keys=True, allow_nan=False) + "\n").encode("utf-8")


if __name__ == "__main__":
    if render() != (HERE/"Results.json").read_bytes():
        raise SystemExit("Report mismatch")
    print("PIP-408 verified. 19 reviews at 50 cents, 3 preliminary buy-impact holds, 0 exact pairs.")
