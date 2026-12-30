"""Supplementary synthetic identity checks for cases claiming an acquired lot."""
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))
from reconcile import evaluate

LABELS = {"lot", "cycle", "quote_id", "asset", "route", "decimals", "settlement"}
FIELDS = {"case", "reference", "observation", "check", "entry_link", "exit_links",
          "ending_units"}


def _name(value):
    return type(value) is str and bool(value) and value.strip() == value


def _valid(origin):
    return (type(origin) is dict and origin.keys() == LABELS
            and type(origin["decimals"]) is int and 0 <= origin["decimals"] <= 18
            and all(_name(origin[key]) for key in LABELS - {"decimals"}))


def evaluate_bound(bundle):
    """Screen links and independent inventory before reporting a claimed fill."""
    def hold(reason):
        return dict(status="unknown", reason=reason, cash=None, realized=None,
                    remaining=None, rent_held=None, spendable_change=None,
                    spendable_status="unknown")

    if type(bundle) is not dict or bundle.keys() != FIELDS:
        return hold("incomplete_binding")
    origin = bundle["reference"]
    if not _valid(origin):
        return hold("invalid_reference")
    for key in ("observation", "check"):
        if not _valid(bundle[key]) or bundle[key] != origin:
            return hold(key + "_mismatch")
    case = bundle["case"]
    if type(case) is not dict or case.get("submission") != "filled":
        return hold("no_acquired_lot")
    entry = case.get("entry")
    exits = case.get("exits")
    links = bundle["exit_links"]
    if (type(entry) is not dict or type(exits) is not list or type(links) is not list
            or len(links) != len(exits)):
        return hold("unlinked_reports")
    seen = set()
    for index, (report, link) in enumerate(zip([entry, *exits],
                                               [bundle["entry_link"], *links], strict=True)):
        if (type(report) is not dict or type(link) is not dict
                or link.keys() != {"origin", "id", "transaction"}
                or not _valid(link["origin"]) or link["origin"] != origin
                or not _name(link["id"]) or link["id"] != report.get("id")):
            return hold("unmatched_report")
        tx = link["transaction"]
        if index == 0 or report.get("kind") == "fill":
            if not _name(tx) or tx in seen:
                return hold("ambiguous_transaction_charges")
            seen.add(tx)
        elif tx is not None:
            return hold("transaction_without_fill")
    result = evaluate(case)
    if result["status"] == "unknown":
        return result
    count = bundle["ending_units"]
    if type(count) is not int or count != result["remaining"]:
        return hold("ending_units_mismatch")
    return result
