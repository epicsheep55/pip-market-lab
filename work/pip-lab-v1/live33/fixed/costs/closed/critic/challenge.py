"""PIP-486. Examine only the closed study's economic evidence surface.

The study's independent custodian handles seals and round reconciliation.
Do not run the collector or emit rows, identifiers, reasons or timestamps.
"""

import json
from pathlib import Path


def _check(condition):
    if not condition:
        raise ValueError("unexpected study evidence shape")


def _keys(row, fields):
    _check(type(row) is dict and set(row) == set(fields.split()))


def _failed_attempt(item):
    if item is None:
        return
    _keys(item, "method amount bps event reason")
    _check(item["event"] == "entry_refused")
    _check(item["method"] in ("order", "build"))
    _check(type(item["amount"]) is int and type(item["bps"]) is int)
    _check(item["reason"] in {"entry_impact", "entry_response",
                               "entry_route_refused", "entry_wrong_pool"})


def _detail(item):
    _check(type(item) is dict and type(item.get("dispatches")) is int)
    _check(item["dispatches"] in (0, 1))
    fields = "position slot dispatches measures"
    if "begin_ns" in item:
        fields += " begin_ns finish_ns review_ns"
    _keys(item, fields)
    _check(item["measures"] is None)


def _diagnostic(item):
    _keys(item, "position slot reason rug flags chart_ready macro_observed target_8 votes faults yes")
    _check(type(item["target_8"]) is int and item["reason"] in
           {"assigned", "repeat", "safety_refused"})
    _check(type(item["votes"]) is dict and len(item["votes"]) == 12
           and all(type(v) is bool for v in item["votes"].values()))
    _check(type(item["flags"]) is dict and all(type(v) is bool for v in item["flags"].values()))
    if item["flags"]:
        _keys(item["flags"], "adverse creator_history macro migration mint rate recent_sale "
                             "report safety tape_checked usd_mark")
    _check(type(item["rug"]) is list and set(item["rug"]) <=
           {"contract_refused", "largest_refused", "lp_lock_refused"})


def _released():
    folder = Path(__file__).resolve().parents[3] / "operator" / "study" / "one"
    read = lambda file: json.loads((folder / file).read_bytes())
    registration = read("Research.json")
    profile = registration["profile"]
    _check(profile["reference_only"] is True and profile["funded"] is False)
    for template in (profile, registration["synthetic_sizing"]):
        _check(all(template[k] is False for k in ("connected", "armed", "authorized", "pending")))
    detail = read("Detail.json")
    _check(detail["authorization"] is False)
    _check(detail["details"] and detail["diagnostics"] and detail["requests"])
    for item in detail["details"]:
        _detail(item)
    for item in detail["diagnostics"]:
        _diagnostic(item)
    kinds = set()
    for item in detail["requests"]:
        _keys(item, "kind ns position slot us")
        kinds.add(item["kind"])
    _check(kinds == {"price", "entry"})
    saw_attempt = False
    for cycle in read("Observations.json")["cycles"]:
        for row in cycle["rows"] or ():
            _keys(row, "slot coin pool selected started preflight amount attempt")
            _failed_attempt(row["attempt"])
            saw_attempt |= row["attempt"] is not None
    _check(saw_attempt)


def tests() -> dict:
    _released()
    # Artificial alteration checks lock this audit to the original shape.
    # Newly collected measures would require a fresh interpretation.
    attempt = dict(method="order", amount=500_000, bps=74, event="entry_refused",
                   reason="entry_impact")
    detail = dict(position=1, slot=1, dispatches=1, measures=None)
    diag = dict(position=1, slot=1, reason="assigned", rug=[], flags={},
                chart_ready=True, macro_observed=True, target_8=400_000,
                votes={str(i): False for i in range(12)}, faults=0, yes=0)
    checks = 0
    for validator, baseline, alterations in (
        (_failed_attempt, attempt, (dict(event="pair"), dict(reason="entry_fee_invalid"),
                                    dict(minimum=515000), dict(actual_fee=0), dict(profit=1))),
        (_detail, detail, (dict(dispatches=2), dict(dispatches=True), dict(measures={}),
                           dict(measures=0), dict(refund=0))),
        (_diagnostic, diag, (dict(target_8=True), dict(votes=dict(diag["votes"], **{"0": 1})),
                             dict(flags={"rate": 1.0}), dict(fee_avoidable=True))),
    ):
        validator(baseline)
        for patch in alterations:
            try:
                validator(dict(baseline, **patch))
            except ValueError:
                checks += 1
            else:
                raise AssertionError("unsupported monetary inference admitted")
    return dict(synthetic_rejections=checks, retained_pair_measurements=False,
                witnessed_money_movement=False, actual_cost=None, realized_result=None,
                lower_fee_would_rescue=None, live_authority=False)
