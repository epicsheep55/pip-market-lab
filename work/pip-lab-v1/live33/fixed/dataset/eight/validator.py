"""Single anonymous $8 feasibility record. No I/O, accounts, execution or scoring."""
import json


_ROW = frozenset("position slot coin pool".split())
_HEADER = _ROW | frozenset("v origin route status tier_bps amount method bps reason cost entry sale".split())
_DISPATCH = _ROW | frozenset("kind method amount bps quote".split())
_RECEIPT = (_DISPATCH - {"quote"}) | {"nominal", "minimum"}
_METHOD = {"order": 74, "build": 75}
_HELD = frozenset("macro market migration safety preflight chart expired missing_input repeat".split())
_OUTCOMES = frozenset("no_nomination unsupported_amount held_before_pricing attempted refused valid_exact_pair".split())
_REFUSALS = frozenset("""
    bridge cooldown fee_invalid http http_400 impact impact_unknown invalid_amount malformed market_expired
    rate_limit response route_refused split_refused stale_or_invalid timeout unavailable
    unexpected_fields wrong_pool
""".split()) | {edge+"_"+code for edge in ("candidate", "bridge") for code in
                 ("bad_bps","alternatives3","alternatives_other","both3","both_other","malformed","unknown")}
_METHOD_REFUSALS = {"order": {"asset_or_amount", "slippage"},
                    "build": {"preview_price", "preview_refused", "setup"}}
_GENERIC = frozenset("unknown reader_error timeout batch_elapsed market_expired price_band".split())
_U64 = (1 << 64) - 1


class _Invalid(Exception):
    pass


def _need(ok, code):
    if not ok:
        raise _Invalid(code)


def _shape(obj, keys):
    return type(obj) is dict and all(type(k) is str for k in obj) and obj.keys() == keys


def _number(n, low=1, high=_U64):
    return type(n) is int and low <= n <= high


def _enum(value, options):
    return type(value) is str and value in options


def _read(data):
    if type(data) is not bytes:
        return data
    _need(1 <= len(data) <= 8192, "json_size")

    def unique(items):
        obj = dict(items)
        _need(len(obj) == len(items), "duplicate_key")
        return obj

    def units(text):
        _need(text.isascii() and text.isdigit() and len(text) <= 20, "integer")
        return int(text)

    def reject(_):
        raise _Invalid("integer")

    return json.loads(data.decode("ascii"), object_pairs_hook=unique, parse_int=units,
                      parse_float=reject, parse_constant=reject)


def _join(frame, row, kind, debit):
    _need(all(_number(frame[k]) and frame[k] == row[k] for k in _ROW), "row_binding")
    _need(type(frame["kind"]) is str and frame["kind"] == kind
          and type(frame["method"]) is str and frame["method"] == row["method"], "leg_binding")
    _need(_number(frame["amount"]) and frame["amount"] == debit, "quantity_binding")


def _leg(row, kind, debit):
    request = row[kind]
    _need(_shape(request, _DISPATCH), "dispatch_fields")
    _join(request, row, kind, debit)
    _need(_number(request["bps"]) and request["bps"] == row["bps"], "request_bps")
    q = request["quote"]
    if q is None:
        return None
    _need(_shape(q, _RECEIPT), "quote_fields")
    _join(q, row, kind, debit)
    nominal, minimum, bps = q["nominal"], q["minimum"], q["bps"]
    _need(_number(nominal) and _number(minimum) and minimum <= nominal, "quote_units")
    if row["method"] == "build":
        _need(_number(bps, 75, 75), "returned_bps")
        _need(minimum == (nominal*9925+9999)//10000, "build_threshold")
    else:
        _need(_number(bps, 0, 75), "returned_bps")
        _need(abs(minimum*10000 - nominal*(10000-bps)) < 10000
              and minimum*10000 >= nominal*9925, "order_threshold")
    return minimum


def _classify(row):
    _need(_shape(row, _HEADER), "record_fields")
    _need(_number(row["v"],1,1) and _enum(row["route"], ("guarded",)), "scope")
    _need(_enum(row["origin"], ("synthetic","observed")), "origin")
    # The only frozen public comparison used fixed $10 prices. No native
    # observation archive or trusted attestation is registered by this module.
    _need(row["origin"] == "synthetic", "unverified_observation")
    _need(_number(row["position"], 1, 65535), "position")
    _need(_enum(row["method"], _METHOD) and _number(row["bps"])
          and row["bps"] == _METHOD[row["method"]], "method")
    status, reason = row["status"], row["reason"]
    _need(_enum(status, _OUTCOMES), "status")
    if status == "valid_exact_pair":
        _need(_enum(row["cost"], ("cost_unknown",)), "cost")
    else:
        _need(row["cost"] is None, "cost")
    if status in ("no_nomination", "unsupported_amount", "held_before_pricing"):
        _need(row["entry"] is None and row["sale"] is None, "premature_price")
    if status == "no_nomination":
        _need(all(row[k] is None for k in ("slot","coin","pool","amount","tier_bps","reason")), "nomination")
        return [status]
    _need(_number(row["slot"],1,3) and _number(row["coin"],1,65535)
          and _number(row["pool"],1,65535), "ordinals")
    tier, amount = row["tier_bps"], row["amount"]
    _need(_number(tier) and _number(amount), "size_type")
    _need(tier != 1000 and amount != 800000, "excluded_80")
    _need(tier in (500,750) and amount*10000 == 8_000_000*tier, "native_size")
    if amount == 400000:
        _need(status == "unsupported_amount" and _enum(reason, ("below_floor",))
              and row["entry"] is None and row["sale"] is None, "unsupported_40")
        return [status]
    _need(status != "unsupported_amount", "supported_amount")
    if status == "held_before_pricing":
        _need(_enum(reason, _HELD), "hold_reason")
        return [status]

    # One entry, no retries. A sale request must spend the full guaranteed
    # entry lot, even if that sale was ultimately refused.
    lot = _leg(row, "entry", amount)
    if lot is None:
        _need(row["sale"] is None, "sale_without_lot")
        side, returned = "entry", None
    elif row["sale"] is None:
        # A refusal while waiting for the return leg is not a sale dispatch.
        _need(status == "refused" and _enum(reason, ("pair_elapsed", "exit_market_expired",
              "exit_cooldown", "exit_timeout", "batch_elapsed", "timeout")), "missing_sale")
        return ["attempted", status]
    else:
        side, returned = "exit", _leg(row, "sale", lot)
    if status == "valid_exact_pair":
        _need(reason is None and returned is not None, "incomplete_pair")
        return ["attempted", status, "cost_unknown"]
    _need(returned is None, "unclassified_pair")
    if status == "attempted":
        _need(reason is None, "attempt_reason")
        return [status]
    allowed = _REFUSALS | _METHOD_REFUSALS[row["method"]]
    _need(status == "refused" and type(reason) is str and
          (reason in _GENERIC or (side == "exit" and reason == "pair_elapsed")
           or (reason.startswith(side+"_") and reason[len(side)+1:] in allowed)), "refusal_reason")
    return ["attempted", status]


def check(record):
    """Accept one plain dict or one strict JSON byte string. Never return raw fields."""
    try:
        labels = _classify(_read(record))
    except _Invalid as exc:
        error = exc.args[0]
    except (ValueError, TypeError, KeyError, ArithmeticError, RecursionError):
        error = "malformed"
    else:
        return dict(ok=True, errors=[], origin="synthetic", labels=labels,
                    observed=False, credit=0, authority=False)
    return dict(ok=False, errors=[error], origin=None, labels=[],
                observed=False, credit=0, authority=False)
