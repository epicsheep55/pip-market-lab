"""Signed impact on invented payloads. No quotes, transaction requests or app imports."""
from decimal import Decimal
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
source=runpy.run_path(str(HERE/"cash_cap/harness.py"))
measure=runpy.run_path(str(HERE/"exact_units/rule.py"))["measure"]


def _unique(pairs):
    obj={}
    for key,val in pairs:
        if key in obj:
            raise ValueError("duplicate")
        obj[key]=val
    return obj


def _reject(_):
    raise ValueError("invalid constant")


def leg(raw,side="buy",route="valid",threshold_ok=True):
    """Classify one ordinary public-order leg after envelope checks. Route state is synthetic."""
    out=dict(kind=None,source=None,signed_pct=None,retained_sign=None,installed_reason=None,
             explicit_exit_skipped=False,approval_granted=False,forward_trades=0)
    def finish(reason):
        return dict(out,outcome=reason)
    if (side not in ("buy","sale") or route not in ("valid","wrong_pool","detour","malformed")
            or type(threshold_ok) is not bool):
        return finish("invalid_context")
    if type(raw) is not bytes:
        return finish("invalid_json")
    try:
        obj=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique,parse_float=Decimal,
                       parse_constant=_reject)
    except (ValueError,ArithmeticError,RecursionError):
        return finish("invalid_json")
    if type(obj) is not dict:
        return finish("invalid_json")
    if not threshold_ok:
        return finish("invalid_threshold")
    exact=measure(obj)
    value=exact["signed_pct"]
    out.update(kind=exact["kind"],source=exact["source"],signed_pct=None if value is None else str(value))
    try:
        magnitude=source["impact"](obj)
    except source["Unavailable"] as error:
        if value is not None and value.copy_abs()>1 and float(value.copy_abs())==1:
            out["installed_reason"]="precision_guard"
            return finish("precision_over_limit")
        out["installed_reason"]={"missing price impact":"missing","invalid price impact":"invalid"}.get(
            str(error),"unavailable")
        return finish(exact["kind"] if value is None else "unexpected_difference")
    if value is None or magnitude!=float(value.copy_abs()):
        return finish("unexpected_difference")
    above=value.copy_abs()>1
    if above!=(magnitude>source["MAX_SLIPPAGE_PCT"]):
        return finish("unexpected_difference")
    if route in ("wrong_pool","malformed"):
        return finish(route)
    if route=="detour":
        return finish("mixed_detour_impact" if above else "detour")
    if above:
        out["explicit_exit_skipped"]=side=="buy"
        return finish(side+"_over_limit")
    return finish("within_limit")


def pair(buy,sale=None,buy_route="valid",sale_route="valid"):
    """No synthetic sale is interpreted if the purchase was already blocked."""
    first=leg(buy,"buy",buy_route)
    second=None
    if first["outcome"]=="within_limit" and sale is not None:
        second=leg(sale,"sale",sale_route)
    complete=second is not None and second["outcome"] in ("within_limit","sale_over_limit")
    return dict(buy=first,sale=second,retained_sign=None,retained_side=None,
                impact_check_passed=bool(complete and second["outcome"]=="within_limit"),
                approval_granted=False,forward_trades=0)
