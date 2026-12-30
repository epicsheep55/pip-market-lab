"""Offline consistency check for two independently reproduced paper summaries."""
import hashlib
import json
import re

HOUR = 3600
WEEK = 168 * HOUR
STEP = 6 * HOUR
COSTS = {"standard": (20, 3100), "stress": (50, 6200)}


def digest(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def require(test, reason):
    if not test:
        raise ValueError(reason)


def fields(obj, names):
    require(type(obj) is dict and set(obj) == set(names.split()), "fields")


def whole(*values):
    require(all(type(x) is int for x in values), "integer_required")


def token(value, pattern):
    require(type(value) is str and re.fullmatch(pattern, value), "identifier")
    return value


def check(plan, results, expected_plan, review):
    fields(plan, "author revision unchanged frozen_at last_label windows")
    fields(review, "reviewer plan_hash results_hash as_of independent_replay")
    require(digest(plan) == expected_plan == review["plan_hash"], "plan_changed")
    require(digest(results) == review["results_hash"], "results_changed")
    require(review["independent_replay"] is True, "no_replay")
    author, critic = plan["author"], review["reviewer"]
    for who in (author, critic):
        token(who, r"[a-z][a-z0-9_]{2,31}")
    require(author != critic, "self_review")
    for key in ("revision", "unchanged"):
        token(plan[key], "[0-9a-f]{64}")
    require(plan["unchanged"] != plan["revision"], "same_rule")
    whole(plan["frozen_at"], plan["last_label"], review["as_of"])
    require(0 <= plan["last_label"] < plan["frozen_at"], "prior_outcome_too_late")
    require(all(type(x) is list and len(x) == 2 for x in (plan["windows"], results)), "two_windows")
    previous_end = plan["frozen_at"]
    markets, sources = set(), set()
    for window, result in zip(plan["windows"], results, strict=True):
        fields(window, "market start end")
        start, end = window["start"], window["end"]
        whole(start, end)
        require(start % STEP == 0 and end % STEP == 0 and start < end, "clock")
        require(start - WEEK >= previous_end, "reused_context")
        previous_end = end
        markets.add(token(window["market"], r"[a-z][a-z0-9_]{2,31}"))
        fields(result, "window revision unchanged evidence standard stress")
        require(digest(result["window"]) == digest(window), "wrong_window")
        require(all(result[k] == plan[k] for k in ("revision", "unchanged")), "wrong_rule")
        sources.add(token(result["evidence"], "[0-9a-f]{64}"))
        passive = []
        for case, (bps, fee) in COSTS.items():
            x = result[case]
            fields(x, "start_cash ticket_cap bps fee closed missing net best passive unchanged")
            whole(*x.values())
            require((x["start_cash"], x["ticket_cap"], x["bps"], x["fee"]) ==
                    (8_000_000, 620_000, bps, fee), "different_terms")
            require(x["missing"] == 0, "unresolved")
            require(100 <= x["closed"] <= (end-start)//STEP, "close_count")
            gross = x["passive"] + 620_000 + 2 * fee
            require(gross >= 0, "passive_below_zero")
            # A ticket requires cash covering ten times principal plus fixed allowances.
            # Even a total loss of the smallest funded order leaves this remainder.
            require(x["unchanged"] >= 9 * (420_000 + 2 * fee) - 8_000_000, "unfunded_control")
            passive.append((gross, (10_000 - bps)**2))
            require(x["net"] > max(0, x["passive"], x["unchanged"]), "control")
            require(0 < x["best"] < x["net"] <= x["best"] * x["closed"], "best_trade")
        # A floor of g implies a half-open range [g/d, (g+1)/d) on a common scale.
        (g, d), (h, e) = passive
        require(g*e < (h+1)*d and h*d < (g+1)*e, "inconsistent_passive")
    require(len(markets) == 2 and len(sources) == 2, "same_market_or_evidence")
    require(review["as_of"] >= previous_end, "early_review")


def assess(plan, results, expected_plan, review):
    """The caller supplies the prior plan seal and a separately verified review."""
    try:
        check(plan, results, expected_plan, review)
    except (ValueError, TypeError, KeyError, OverflowError, RecursionError) as error:
        reason = str(error) if type(error) is ValueError else "malformed"
        return {"state": "HOLD", "reasons": [reason], "live_authority": False}
    return {"state": "REVIEW_ONLY", "reasons": [], "live_authority": False}


def example():
    """Artificial control. All timestamps, money and evidence labels are invented."""
    t = 2_000_000_000 // STEP * STEP
    windows = [dict(market=market, start=t+i*32*WEEK, end=t+(i*32+28)*WEEK)
               for i, market in enumerate(("alpha", "beta"))]
    plan = dict(author="researcher", revision=digest("new"), unchanged=digest("old"),
                last_label=t-2*WEEK-1, frozen_at=t-2*WEEK, windows=windows)
    results = []
    for w in windows:
        r = dict(window=w.copy(), revision=plan["revision"], unchanged=plan["unchanged"],
                 evidence=digest(["invented", w["market"]]))
        for name, (bps, fee) in COSTS.items():
            def pnl(per_thousand):
                return 620_000 * (10_000-bps)**2 * per_thousand // 10**11 - 620_000 - 2*fee
            gain = pnl(1035)
            r[name] = dict(start_cash=8_000_000, ticket_cap=620_000, bps=bps, fee=fee,
                           closed=100, missing=0, net=100*gain, best=gain,
                           passive=pnl(1050), unchanged=pnl(1000))
        results.append(r)
    review = dict(reviewer="independent", independent_replay=True, plan_hash=digest(plan),
                  results_hash=digest(results), as_of=windows[-1]["end"]+1)
    return plan, results, digest(plan), review
