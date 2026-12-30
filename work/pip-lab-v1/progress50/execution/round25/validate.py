"""Offline evidence consistency only. No client, wallet, route build or executable action."""
from decimal import Decimal
from importlib.util import module_from_spec, spec_from_file_location
import json
import math
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _rule(name):
    spec = spec_from_file_location("offline_"+name,HERE/name/"rule.py")
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


identity = _rule("cash_cap")
MARKET = dict(identity=identity.check, migration=_rule("stop_gap").check,
              reference=_rule("setup_cost").check)
PRICE = dict(path_identity=identity.check_path, amounts=_rule("exact_units").check,
             time=_rule("quote_guard").check, threshold=_rule("fee_room").check,
             continuity=_rule("repeat_asset").check, labels=_rule("lot_floor").check)
BASE = set(("mint pool at dex migration_verified migration_coverage migration_mint migration_pool "
            "migration_source migration_at reference_only entered approved event roster votes vetoes").split())
OPTION = set("quote_mint token_program profile fee_status buy sale".split())
LEG = set(("at expires_at mode router input_mint output_mint input_raw output_raw minimum_raw "
           "slippage_bps impact_pct steps").split())
STEP = set("label pool input_mint output_mint input_raw output_raw bps".split())


def _result(reasons, market=False, pair=False):
    return dict(market_eligible=market, pair_consistent=pair,
                target_pair=market and pair and not reasons, reasons=reasons,
                execution_verified=False, approval_granted=False, forward_trades=0)


def _shape(x):
    errors = []
    for side in ("buy","sale"):
        q = x.get(side)
        if q is None:
            errors.append(side+"_missing")
            continue
        if type(q) is not dict or q.keys()!=LEG:
            errors.append(side+"_fields")
            continue
        if type(q["steps"]) is not list or any(type(s) is not dict or s.keys()!=STEP for s in q["steps"]):
            errors.append(side+"_step_fields")
        if (type(q["router"]) is not str or not q["router"].strip() or
                (x.get("profile")=="screen74" and q["router"]!="metis")):
            errors.append(side+"_router")
    return errors


def assess(x):
    """Use only for already normalized records. verify(bytes) checks JSON before assessment."""
    try:
        if type(x) is not dict or not BASE<=x.keys()<=BASE|OPTION:
            return _result({"format":["record_fields"]})
        reasons = {}
        for stage, rule in MARKET.items():
            errors = rule(x)
            if errors:
                reasons[stage] = list(errors)
        market = not reasons
        issues = _shape(x)
        if issues:
            reasons["quote_format"] = issues
        if x.get("buy") is not None or x.get("sale") is not None:
            for stage, rule in PRICE.items():
                errors = rule(x)
                if errors:
                    reasons[stage] = list(errors)
        pair = not any(stage in reasons for stage in ("identity","quote_format",*PRICE))
        if x.get("profile")!="screen74":
            reasons["profile"] = ["rehearsal_only" if x.get("profile")=="rehearsal75" else "screen_missing"]
        if x.get("fee_status")!="resolved":
            reasons["fees"] = ["unresolved_fee"]
        return _result(reasons,market,pair)
    except (KeyError,TypeError,ValueError,ArithmeticError,RecursionError):
        return _result({"format":["malformed_projection"]})


def _unique(pairs):
    row = {}
    for key,value in pairs:
        if key in row:
            raise ValueError("duplicate_json_field")
        row[key] = value
    return row


def _number(text):
    value = float(text)
    if not math.isfinite(value) or Decimal(str(value))!=Decimal(text):
        raise ValueError("number_precision")
    return value


def verify(raw):
    """Strict UTF-8 JSON, including duplicate fields and nonfinite numeric literals."""
    if type(raw) is not bytes:
        return _result({"format":["bytes_required"]})
    try:
        x = json.loads(raw.decode("utf-8"),object_pairs_hook=_unique,
                       parse_constant=_number,parse_float=_number)
    except (TypeError,ValueError,ArithmeticError,RecursionError) as error:
        reason = str(error)
        if reason not in ("duplicate_json_field","number_precision"):
            reason = "invalid_json"
        return _result({"format":[reason]})
    return assess(x)
