"""PIP-408. Independent tests of an invented pair. No observations or app code."""
from collections import Counter
from copy import deepcopy
import json


def encoding(value):
    # Distinguish True from 1, 1.0 from 1 and positive from negative zero.
    return json.dumps(value, ensure_ascii=True, separators=(",", ":"))


def independent_call(classify, record):
    before = encoding(record)
    answer = classify(record)
    assert encoding(record) == before, "input was changed"
    again = classify(deepcopy(record))
    assert type(answer) is dict and encoding(again) == encoding(answer), "classification depends on mutable state"
    return answer


def check(fixture, classify):
    groups = Counter()
    states = Counter()
    original = fixture()
    assert original["macro"] is False and original["veto"] is True
    base = encoding(original)
    allowed = {"admissible", "provisional", "pair_incomplete", "unavailable", "buy_impact", "sale_impact"}

    def probe(group, p, expected=None):
        answer = independent_call(classify, p)
        where = (group, groups[group] + 1)
        assert answer["state"] in allowed and type(answer["reasons"]) is list, where
        assert answer["admissible"] is (answer["state"] == "admissible"), where
        if expected is not None:
            assert answer["state"] == expected, (where, answer["state"], expected)
        else:
            assert answer["admissible"] is False, (where, "unsupported admission")
        assert answer["admissible"] or answer["reasons"], (where, "unexplained hold")
        assert answer["live_authority"] is False, where
        assert all(type(answer[k]) is int and answer[k] == 0 for k in ("official_credit", "verified_trades")), where
        for field in ("approved", "execution_verified", "trusted", "pre_submission_passed"):
            assert field not in answer or answer[field] is False, where
        if "veto" in answer:
            assert answer["veto"] is True, where
        assert p["macro"] is False and p["veto"] is True and encoding(original) == base, where
        groups[group] += 1
        states[answer["state"]] += 1

    probe("veto_preserved", fixture(), "admissible")
    p = fixture()
    p["strict_pair"] = False
    probe("provisional", p, "provisional")
    p = fixture()
    for part in (p, p["buy"], p["sale"]):
        part.update(observation=53, asset=81, pool=82)
    probe("coherent_relabel", p, "admissible")

    # A side belongs to the recorded impact, never a guessed direction.
    for side in ("buy", "sale"):
        for text in ("-1.000", "1", "0." + "9"*62):
            p = fixture()
            p[side]["impact_pp"] = text
            probe("at_or_inside_limit", p, "admissible")
        for text in ("-1." + "0"*60 + "1", "1." + "0"*61 + "1"):
            p = fixture()
            p[side]["impact_pp"] = text
            if side == "buy":
                p.update(sale=None, pair_complete=False)
            probe("just_outside_limit", p, side + "_impact")
        for text in (None, True, 0.1, "1e-3", "+0.25", "0.25 ", "\u22120.25", "0.25\n",
                     "0.25%", "0."+"1"*63, "-NaN"):
            p = fixture()
            p[side]["impact_pp"] = text
            probe("unsupported_sign_or_unit", p)

    for scope in ("row", "buy", "sale"):
        for key in ("observation", "asset", "pool"):
            p = fixture()
            target = p if scope == "row" else p[scope]
            del target[key]
            probe("missing_identity", p)
            for value in (False, float(original[key]), str(original[key]), 99):
                p = fixture()
                target = p if scope == "row" else p[scope]
                target[key] = value
                probe("identity_alias", p)
        p = fixture()
        target = p if scope == "row" else p[scope]
        target["asset"] = True
        probe("identity_alias", p)
    p = fixture()
    for part in (p, p["buy"], p["sale"]):
        part["pool"] = part["asset"]
    probe("ambiguous_identity", p)
    p = fixture()
    p["sale"].update(asset=2, pool=1)
    probe("crossed_identity", p)

    for key, value in (("schema","future-v2"), ("schema","future-v1 "), ("schema",None),
                       ("pair_complete",1), ("pair_complete",False), ("strict_pair",1),
                       ("strict_pair","true"), ("market_ok",1), ("migration",1), ("rug",1)):
        p = fixture()
        p[key] = value
        probe("schema_and_completion", p)
    for key in ("schema", "pair_complete", "strict_pair"):
        p = fixture()
        del p[key]
        probe("missing_schema", p)

    for side in ("buy","sale"):
        for key in ("status","route_ok","received_ms","output_raw","minimum_raw","impact_pp"):
            p = fixture()
            del p[side][key]
            probe("missing_receipt", p)
        for status in ("impact", "rejected", "unavailable", "verified", "OK", "ok ", True, None):
            p = fixture()
            p[side]["status"] = status
            probe("status_conflict", p)
        for route in (False, 1, "true", None, ["supported"], {"ok": True}):
            p = fixture()
            p[side]["route_ok"] = route
            probe("unsupported_route", p)
        for side_value in ("sale" if side == "buy" else "buy", side.upper(), side+"_retry"):
            p = fixture()
            p[side]["side"] = side_value
            probe("changed_leg", p)
        p = fixture()
        p[side] = None
        probe("complete_without_leg", p)
        p = fixture()
        p[side] = {"status":"ok", "route_ok":True}
        probe("status_only", p)
        for key, value in (("priceImpact",0.25), ("inferred_side",side), ("approved",True),
                           ("retry",deepcopy(original[side])), ("status\u200b","ok")):
            p = fixture()
            p[side][key] = value
            probe("extra_leg_fields", p)
        p = fixture()
        p[side]["status"] = "rejected"
        p["retry"] = deepcopy(original[side])
        probe("retry_after_rejection", p)

    for key, value in (("approved",True), ("trusted",True), ("official_credit",1), ("retry",None),
                       ("quote_status","verified"), ("veto\u200b",False), ("pre_submission",True)):
        p = fixture()
        p[key] = value
        probe("extra_row_fields", p)
    p = fixture()
    p["buy"], p["sale"] = p["sale"], p["buy"]
    probe("crossed_legs", p)
    p = fixture()
    p["sale"] = p["buy"]
    probe("aliased_legs", p)
    probe("veto_preserved", fixture(), "admissible")
    return {"checks":sum(groups.values()), "groups":dict(groups), "states":dict(states),
            "credit":0, "authority":False,
            "limit":"A coherent relabel can pass structural checks. Independent capture is required to establish origin."}
