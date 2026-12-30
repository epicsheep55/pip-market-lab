"""Anonymous local measurement only. No file, network, execution or authority path."""
from decimal import Decimal
import json
import re

U64 = 2**64
LINK = {"observation", "asset", "pool"}
FLAGS = {"market_ok", "migration", "rug", "macro", "veto", "pair_complete", "strict_pair"}
ROOT = LINK | FLAGS | {"schema", "principal", "migration_ms", "market_ms", "review_ms", "buy", "sale"}
LEG = LINK | {"side", "status", "input_raw", "output_raw", "minimum_raw", "requested_bps",
              "impact_pp", "requested_ms", "received_ms", "expires_ms", "route_ok"}


def fixture():
    """New invented quantities and anonymous ordinals. No archive or authentic receipt."""
    identity = dict(observation=1, asset=1, pool=2)
    def part(side, start, amount, expected, minimum, impact):
        return dict(**identity, side=side, status="ok", input_raw=amount, output_raw=expected,
                    minimum_raw=minimum, requested_bps=74, impact_pp=impact, requested_ms=start,
                    received_ms=start + 1000, expires_ms=None, route_ok=True)
    return dict(**identity, schema="future-v1", principal=500000, migration_ms=910000,
                market_ms=910000, review_ms=1000000, market_ok=True, migration=True, rug=True,
                macro=False, veto=True, pair_complete=True, strict_pair=True,
                buy=part("buy", 940000, "500000", "1000", "993", "0.25"),
                sale=part("sale", 952000, "993", "490000", "486374", "-0.25"))


def _out(state, *reasons):
    return dict(state=state, reasons=list(dict.fromkeys(reasons)), admissible=state == "admissible",
                trusted=False, live_authority=False, verified_trades=0, official_credit=0)


def _shape(x, fields):
    return type(x) is dict and all(type(k) is str for k in x) and x.keys() == fields


def _positive(n):
    return type(n) is int and 0 < n < U64


def _raw(s):
    if type(s) is str and len(s) <= 20 and re.fullmatch(r"[1-9][0-9]*", s) and _positive(int(s)):
        return int(s)
    return None


def _impact(s):
    if type(s) is str and len(s) <= 64 and re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?", s):
        return Decimal(s).copy_abs()
    return None


def _leg(p, side, problems):
    leg = p[side]
    if not _shape(leg, LEG):
        problems.append(side + ("_missing" if leg is None else "_shape"))
        return None
    if (type(leg["side"]) is not str or leg["side"] != side or
            any(not _positive(leg[k]) or leg[k] != p[k] for k in LINK)):
        problems.append(side + "_binding")
        return None
    impact = _impact(leg["impact_pp"])
    if impact is None:
        problems.append(side + "_impact_unmeasured")
    if leg["route_ok"] is not True:
        problems.append(side + "_route")
    if type(leg["status"]) is not str or leg["status"] != "ok":
        if type(leg["status"]) is str and leg["status"] in ("rejected", "unavailable"):
            problems.append(side + "_" + leg["status"])
        else:
            problems.append(side + "_not_ok")
    if type(leg["requested_bps"]) is not int or leg["requested_bps"] != 74:
        problems.append(side + "_profile")
    amount, expected, minimum = (_raw(leg[k]) for k in ("input_raw", "output_raw", "minimum_raw"))
    if None in (amount, expected, minimum) or not (9926 * expected <= 10000 * minimum <= 10000 * expected):
        problems.append(side + "_quantities")
    start, end, expiry = (leg[k] for k in ("requested_ms", "received_ms", "expires_ms"))
    review = p["review_ms"]
    if not (_positive(start) and _positive(end) and p["market_ms"] <= start <= end <= review
            and review - start <= 60000 and (expiry is None or _positive(expiry) and expiry > review)):
        problems.append(side + "_timing")
    return amount, minimum, impact


def classify(p):
    """Measure one proposed future-v1 packet at its own review. Never stitch or price a hold."""
    if not _shape(p, ROOT) or type(p["schema"]) is not str or p["schema"] != "future-v1":
        return _out("unavailable", "shape")
    if any(not _positive(p[k]) for k in LINK) or p["asset"] == p["pool"]:
        return _out("unavailable", "identity")
    if type(p["principal"]) is not int or p["principal"] != 500000:
        return _out("unavailable", "outside_exact_size")
    if any(type(p[k]) is not bool for k in FLAGS) or p["veto"] != (not (p["rug"] and p["macro"])):
        return _out("unavailable", "unresolved_flags")
    if not (p["market_ok"] and p["migration"] and p["rug"]):
        return _out("unavailable", "not_preliminary")
    migration, market, review = (p[k] for k in ("migration_ms", "market_ms", "review_ms"))
    if not (all(_positive(x) for x in (migration, market, review))
            and migration <= market <= review <= migration + 90000):
        return _out("unavailable", "market_clock")
    problems = []
    buy = _leg(p, "buy", problems)
    sale = _leg(p, "sale", problems)
    if buy and buy[0] != p["principal"]:
        problems.append("wrong_principal")
    if buy and sale and buy[1] != sale[0]:
        problems.append("wrong_sale_lot")
    if not p["pair_complete"]:
        problems.append("original_incomplete")
    if not any(reason.endswith("_timing") for reason in problems) and buy and sale:
        b, s = p["buy"], p["sale"]
        if not (b["received_ms"] <= s["requested_ms"] <= b["requested_ms"] + 12000):
            problems.append("pair_timing")
    # An explicit numeric refusal survives a skipped sale, a second issue or a veto.
    # Keep the rejected side as a diagnostic only. No amount is returned here.
    over = [side + "_impact" for side, detail in (("buy", buy), ("sale", sale))
            if detail and detail[2] is not None and detail[2] > 1]
    if over:
        return _out(over[0], *over, *problems)
    if problems:
        no_first_price = not sale and (not buy or "buy_unavailable" in problems or "buy_rejected" in problems)
        state = "unavailable" if no_first_price else "pair_incomplete"
        return _out(state, *problems)
    if not p["strict_pair"]:
        return _out("provisional", "strict_pair_unconfirmed")
    return dict(**_out("admissible"), input_micro_usdc=str(buy[0]), minimum_lot_raw=str(buy[1]),
                minimum_back_micro_usdc=str(sale[1]))


def _unique(items):
    obj = dict(items)
    if len(items) != len(obj):
        raise ValueError("ambiguous object")
    return obj


def _reject(_):
    raise ValueError("unsupported numeric type")


def decode(raw):
    """Optional bounded byte boundary. No accidental duplicate fields, floats or NaN."""
    if type(raw) is not bytes or not 0 < len(raw) <= 8192:
        return _out("unavailable", "encoding")
    try:
        p = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique, parse_float=_reject,
                       parse_constant=_reject)
    except (ValueError, RecursionError):
        return _out("unavailable", "encoding")
    return classify(p)


def examine(raw, receipt=None):
    """Recommended local boundary. Require a separately retained anonymous review.

    receipt is an independently projected completed-pair check for this exact
    observation. Its two minimum fields follow PIP-394. Nothing here can prove
    the origin or independence of a supplied record.
    """
    out = decode(raw)
    if not out["admissible"]:
        return out
    if receipt is None:
        return _out("provisional", "independent_confirmation_missing")
    # The immutable byte string has already passed the bounded decoder.
    p = json.loads(raw.decode("utf-8"))
    binding = {key: p[key] for key in (*sorted(LINK), "review_ms", "principal")}
    binding.update(buy_ms=p["buy"]["requested_ms"], sale_ms=p["sale"]["requested_ms"],
                   token_units=out["minimum_lot_raw"], micro_usdc=out["minimum_back_micro_usdc"])
    if not _shape(receipt, binding.keys()) or any(
            type(receipt[k]) is not type(v) or receipt[k] != v for k, v in binding.items()):
        return _out("pair_incomplete", "independent_binding_mismatch")
    return out


def retained(row):
    """PIP-401 side labels only. This path can never emit quantities or admit a price."""
    side = row.get("side")
    if (row.get("quote_reason") == "impact" and row.get("impact_kind") == "above"
            and side in ("buy", "sale")):
        reasons = ["recorded_over_cap"]
        if row.get("route_also") is True:
            reasons.append("route_flag_also")
        if row.get("exit_skipped") is True:
            reasons.append("sale_skipped")
        return _out(side + "_impact", *reasons)
    if row.get("quote") is True:
        return _out("provisional", "no_raw_lot_or_leg_clocks")
    if row.get("quote_reason") == "verified":
        return _out("pair_incomplete", "label_without_pair")
    if row.get("quote_reason") == "no_sale":
        return _out("unavailable", "no_verified_recent_sale")
    if row.get("quote_reason") == "safety":
        return _out("unavailable", "safety")
    return _out("unavailable", "insufficient_evidence")
