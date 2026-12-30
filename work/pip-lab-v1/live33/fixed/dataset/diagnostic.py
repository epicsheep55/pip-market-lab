"""Unapplied reference diagnostic. No transport, logging, writes or voting."""
from decimal import Decimal, localcontext
from hashlib import sha256
from math import isfinite
from pathlib import Path
from runpy import run_path


def load(relative, pin, name):
    path = Path(__file__).resolve().parents[2] / relative
    if sha256(path.read_bytes()).hexdigest() != pin:
        raise ValueError("changed schema")
    return run_path(str(path))[name]


classify = load("route_class/classify.py", "bfa8c688bc781869899a053ff5a830123b7a8d13e5554c9b452a98dc61801e36", "classify")
split_detail = load("field/routing/split_detail.py", "d1c380a1ffc7434573cc3232632973e1076b2a9244eeda525badf262757863ca", "split_detail")
SPLITS = ("bps_null","bps_type","bps_nonpositive","bps_over_max","candidates_type","candidates_present")
SIDES = ("entry","exit")
PHASES = ("preflight","request","age_over_limit","header_invalid","transfer_expired","clock_invalid","split_refused","route","accepted")
NO_DETAIL = ("unknown", "unknown")
SEC = 1_000_000_000
REQUEST_ERRORS = frozenset("http http_400 cooldown rate_limit response unavailable setup timeout malformed".split())
ROUTE_ERRORS = frozenset(("malformed invalid_amount impact_unknown unexpected_fields route_refused "
                         "asset_or_amount slippage bridge intermediate wrong_pool fee_invalid "
                         "route_inconsistent preview_invalid preview_refused direct_required "
                         "preview_inputs preview_price impact estimate_impact bridge_impact").split())
BUILD_ERRORS = frozenset(("market_expired preview_invalid preview_refused direct_required "
                         "preview_inputs preview_price estimate_impact").split())


def observe_split(step, audited):
    """At the existing unsupported-split raise only. Never retain a step."""
    why = split_detail(step)
    if why not in SPLITS or type(audited) is not bool:
        return NO_DETAIL
    return (why, "audited" if audited else "bridge")


def need(condition):
    if not condition:
        raise ValueError("inconsistent observation")


def stamp(value):
    return type(value) in (float, int) and 0 < value < 253402300800 and isfinite(value)


def units(value):
    return type(value) is int and 0 < value < 2**64


def invalid():
    return dict(cycle=None, slot=None, source="unknown", result="invalid", leg="none",
                stage="unknown", reason="unknown", split="unknown", hop="unknown", entry_units=None,
                entry_called=False, exit_called=False, both_clocks_matched=False,
                quantity_matched=False, identity_matched=False, pair_fresh_at_review=False,
                fresh_at_observation=False)


def extract(scan, legs):
    """Wall-clock comparison for the earlier test fixtures. Use receipt for both clocks."""
    try:
        return _extract(scan, legs)
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError):
        return invalid()


def _extract(s, legs):
    need(type(s) is dict and type(legs) is list and len(legs) <= 2)
    need(type(s["cycle"]) is int and 0 < s["cycle"] < 2**53)
    need(type(s["slot"]) is int and 1 <= s["slot"] <= 3)
    need(type(s["source"]) is str and s["source"] in ("order","build") and s["reference_only"] is True)
    need(type(s["plan_amount"]) in (int,float) and Decimal(str(s["plan_amount"]))*1000000 == 500000)
    need(type(s["ticket"]) is object and type(s["run"]) is object and s["run"] is not s["ticket"])
    need(all(type(s[k]) is str and s[k] for k in ("asset","pool")) and s["asset"] != s["pool"])
    now, published, seen = s["review_at"], s["published_at"], s["observed_at"]
    need(all(stamp(v) for v in (now,published,seen)) and now <= published <= seen)
    out = invalid()
    out.update(cycle=s["cycle"], slot=s["slot"], source=s["source"])
    label = classify(s["quote_status"])
    if s["source"] != "build":
        need(label != "rate_changed" and label.partition("_")[2] not in BUILD_ERRORS)
    last = 0
    for i, leg in enumerate(legs):
        side = SIDES[i]
        need(type(leg) is dict and leg["side"] == side)
        need(leg["run"] is s["run"] and leg["ticket"] is s["ticket"])
        for field in ("asset","pool","cycle","slot","source"):
            need(type(leg[field]) is type(s[field]) and leg[field] == s[field])
        need(type(leg["phase"]) is str and leg["phase"] in PHASES)
        need(stamp(leg["at"]) and stamp(leg["end"]) and last <= leg["at"] <= leg["end"] <= now)
        last = leg["end"]
        need(units(leg["debit"]) and leg["debit"] == (500000 if not i else legs[0]["minimum"]))
        called = leg["phase"] != "preflight"
        out[side+"_called"] = called
        if not i and called:
            out["entry_units"] = 500000
        if leg["phase"] == "accepted":
            need(units(leg["minimum"]) and leg.get("split") is None)
        else:
            need(i == len(legs)-1 and leg.get("minimum") is None)
    out["identity_matched"] = bool(legs)
    out["quantity_matched"] = len(legs) == 2 and out["exit_called"]
    if label == "complete":
        need(s["quote_coverage"] is True and s["quote_full"] is True)
        need(len(legs)==2 and legs[-1]["phase"] == "accepted")
        a, b = legs
        need(s["asset"] == s["quote_mint_in_scope"] and s["pool"] == s["quote_pool"])
        for field, value in (("entry_quote_raw",a["debit"]),("tokens_quote_raw",a["minimum"]),
                             ("return_quote_raw",b["minimum"])):
            need(units(s[field]) and s[field] == value)
        for field, value in (("quote_at",a["at"]),("exit_quote_at",b["at"])):
            need(stamp(s[field]) and stamp(s["status_"+field]))
            need(s[field] == s["status_"+field] == value)
        need(last <= a["at"]+12 and now <= a["at"]+60)
        out.update(result="pair",reason=label,stage="review",both_clocks_matched=True,
                   pair_fresh_at_review=True,fresh_at_observation=seen <= a["at"]+60)
        return out
    need(s["quote_coverage"] is False)
    need(s.get("status_quote_at") is None and s.get("status_exit_quote_at") is None)
    need(label != "unknown")
    # A refusal *during* refresh clears both legs. A completed quote that ages
    # out during review retains its original evidence and is checked below.
    aged = label in ("entry_expired_or_missing","exit_expired_or_missing")
    if aged:
        need(len(legs)==2 and all(event["phase"]=="accepted" for event in legs))
    if not aged:
        need(s.get("quote_full") is False)
        need(all(s.get(k) is None for k in ("quote_at","exit_quote_at","entry_quote_raw",
                  "tokens_quote_raw","return_quote_raw","impact_pct","quote_usdc_price")))
        need(all(s.get(k,"")=="" for k in ("quote_mint_in_scope","quote_pool")))
    if not legs:
        need(label in {"pair_missing","safety","recency","deferral","no_reader","chart","account","setup"})
        out.update(result="missing", reason=label, stage="before")
        return out
    final = legs[-1]
    side, phase = final["side"], final["phase"]
    out.update(reason=label,leg=side,stage=phase,result="refused")
    if phase == "accepted":
        if len(legs)==1:
            # A Build estimate above the limit throws inside measure(), before
            # any validated minimum returns. Only the ordinary post-leg check
            # can stop between accepted entry and exit.
            need(label == "entry_impact" and s["source"] == "order")
            out.update(stage="after_entry")
            return out
        need(label in ("exit_market_expired","pair_expired","rate_changed",
                       "entry_expired_or_missing","exit_expired_or_missing"))
        # Exit end is the reader's immediately following round-trip check.
        # Its failure preempts market revalidation and all later outcomes.
        need((last > legs[0]["at"]+12) == (label == "pair_expired"))
        if aged:
            need(s["quote_full"] is True and s["quote_pool"]==s["pool"] and s["quote_mint_in_scope"]==s["asset"])
            for field, value in (("entry_quote_raw",legs[0]["debit"]),("tokens_quote_raw",legs[0]["minimum"]),
                                 ("return_quote_raw",legs[1]["minimum"])):
                need(units(s[field]) and s[field]==value)
            need(stamp(s["quote_at"]) and stamp(s["exit_quote_at"]))
            need(s["quote_at"]==legs[0]["at"] and s["exit_quote_at"]==legs[1]["at"])
            # Trial checks the earlier entry clock first, before checking exit.
            need(label=="entry_expired_or_missing" and now > legs[0]["at"]+60)
            out["leg"]="entry"
        out.update(stage="after_pair",result="refused" if label == "rate_changed" else "expired")
        return out
    need(label.startswith(side+"_"))
    if label == side+"_setup":
        # These distinct local reasons collapse to the same public reason class.
        if s["quote_status"] == side+" invalid endpoint":
            need(phase == "request")
        elif s["quote_status"] == side+" requires public market client":
            need(phase == "preflight")
        else:
            need(phase == "preflight" and side == "entry" and s["source"] == "build"
                 and s["quote_status"] in ("entry public preview unavailable",
                                           "entry unverified route preview market"))
    if phase == "split_refused":
        need(label == side+"_split_refused")
        detail = final.get("split")
        need(detail is None or type(detail) is tuple)
        kind, hop = NO_DETAIL if detail is None else detail
        need((kind,hop)==NO_DETAIL or (type(kind) is str and type(hop) is str and
             kind in SPLITS and hop in ("audited","bridge")))
        out.update(split=kind,hop=hop)
    else:
        need(final.get("split") is None and label != side+"_split_refused")
        if phase in ("age_over_limit","transfer_expired","clock_invalid","header_invalid"):
            need(label == side+"_stale_or_invalid")
            out["result"] = "expired" if phase in ("age_over_limit","transfer_expired") else "stale_or_invalid"
        elif label == side+"_stale_or_invalid":
            need(phase == "request")
            out["result"] = "stale_or_invalid"
        elif phase == "preflight":
            need(label in (side+"_market_expired",side+"_setup",side+"_cooldown",
                           side+"_preview_inputs",side+"_timeout"))
            if label == side+"_market_expired":
                out["result"] = "expired"
        elif phase == "request":
            need(label.partition("_")[2] in REQUEST_ERRORS)
        else:
            need(phase == "route" and label.partition("_")[2] in ROUTE_ERRORS)
    return out


def receipt(scan, legs):
    """Require both wall and monotonic order without emitting clock readings.

    A local call is an entry to the reader helper. It is not proof of network
    delivery. Late observation cannot change whether the pair was fresh at review.
    """
    try:
        out = _extract(scan, legs)
        times = [event[k] for event in legs for k in ("at_ns","end_ns")]
        times.extend(scan[k] for k in ("review_ns","published_ns","observed_ns"))
        need(all(type(x) is int and x >= 0 for x in times))
        need(all(a <= b for a,b in zip(times, times[1:])))
        if len(legs) == 2 and legs[1]["phase"] == "accepted":
            origin = legs[0]["at_ns"]
            elapsed = legs[1]["end_ns"] - origin
            # Clock disagreement cannot diagnose an expiry or certify a pair.
            need((elapsed > 12*SEC) == (out["reason"] == "pair_expired"))
            if out["result"] == "pair":
                need(scan["review_ns"]-origin <= 60*SEC)
                out["fresh_at_observation"] &= scan["observed_ns"]-origin <= 60*SEC
            if out["reason"] == "entry_expired_or_missing":
                need(scan["review_ns"]-origin > 60*SEC)
        return out
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError):
        return invalid()


def screen(expected, rows):
    """Return the complete ordered projection, or None on an incomplete join.

    'expected' comes from completed status. One private ticket is created before
    each candidate review. All observations in this batch share one run and cut.
    """
    try:
        need(type(expected) is int and 0 <= expected <= 3)
        need(type(rows) is list and len(rows) == expected)
        seen, projected = set(), []
        for i, (scan, legs) in enumerate(rows, 1):
            item = receipt(scan, legs)
            need(item["result"] != "invalid" and item["slot"] == i)
            need(scan["ticket"] not in seen)
            seen.add(scan["ticket"])
            if i > 1:
                first, prev = rows[0][0], rows[i-2][0]
                need(scan["run"] is first["run"])
                need(all(scan[k] == first[k] for k in
                     ("cycle","published_at","published_ns","observed_at","observed_ns")))
                need(prev["review_at"] <= scan["review_at"] and prev["review_ns"] <= scan["review_ns"])
            projected.append(item)
        return projected
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError):
        return None


def build_trace(scan, legs):
    """Additional arithmetic evidence for a complete reference Build result only.

    Compare response, decoded and retained fields before discarding all amounts.
    This checks consistency of the given observations. It is not a decoder,
    provider verification, risk vote or market-eligibility decision.
    """
    try:
        item = receipt(scan, legs)
        need(item["source"] == "build" and item["result"] == "pair")
        dp, price, rate = (scan[k] for k in ("decimals","price","quote_usdc_price"))
        need(type(dp) is int and 0 <= dp <= 18)
        need(type(price) in (int,float) and isfinite(price) and price >= 1e-20)
        need(type(rate) in (int,float) and .995 <= rate <= 1.005)
        with localcontext(prec=96):
            spot, fx = Decimal(str(price)), Decimal(str(rate))
            scale = Decimal(10)**dp
            for side, leg in zip(SIDES, legs, strict=True):
                need(type(leg["bps"]) is int and leg["bps"] == 75)
                raw, floor, quoted = leg["debit"], leg["minimum"], leg["decoded_out"]
                need(units(quoted) and units(leg["wire_out"]) and quoted == leg["wire_out"])
                need(units(leg["wire_in"]) and raw == leg["wire_in"])
                need(units(leg["decoded_minimum"]) and floor == leg["decoded_minimum"])
                need(units(leg["wire_minimum"]) and floor == leg["wire_minimum"])
                need(floor == (quoted*9925+9999)//10000)
                if side == "entry":
                    numerator, denominator = raw*fx*scale, 1_000_000*spot
                else:
                    numerator, denominator = raw*spot*1_000_000, scale*fx
                need(numerator*Decimal(".97") <= floor*denominator and
                     quoted*denominator <= numerator*Decimal("1.03"))
        return dict(item, nominal_and_minimum_checked=True)
    except (ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError):
        return None
