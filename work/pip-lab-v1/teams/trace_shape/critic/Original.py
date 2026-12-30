"""PIP-94. Classify abstract observations only. Never reads or emits transaction data."""
from dataclasses import dataclass
from typing import NamedTuple


INCONCLUSIVE = "Inconclusive"
OBSERVED = ("The simulation report lists a System account-creation instruction under the "
            "PumpSwap buy, with the simulated payer as source and the expected tracker "
            "as destination. The balance difference remains unexplained.")


class Notice(NamedTuple):
    decision: str
    detail: str


NO_DETAIL = Notice("refused", INCONCLUSIVE)
REPORT_ONLY = Notice("refused", OBSERVED)


@dataclass(frozen=True)
class IndependentChecks:
    """Prerequisites outside the model. No field in an RPC response proves these."""
    evidence_source_trusted: bool
    request_and_response_correlated: bool
    result_complete: bool
    duplicate_free: bool
    compiled_response_format_reviewed: bool
    address_tables_and_privileges_checked: bool
    direct_outer_buy_bound: bool
    intended_program_and_interface_confirmed: bool
    payer_pool_and_tracker_independently_bound: bool
    entire_native_layout_and_venue_checked: bool
    all_call_identities_and_data_checked: bool
    no_inconsistent_evidence: bool
    prior_decision_is_refusal: bool


# Symbolic role catalog for one frozen example. These names stand for distinct keys.
# This catalog represents only the roles used in the projection. It cannot encode a
# message. Converting a real report to these facts is deliberately out of scope.
STATIC = ("payer", "outer", "system", "other")
WRITABLE = ("pool", "tracker", "another")
READONLY = ("venue", "helper")
OUTER_ROLES = ("unrelated", "audited swap")
FIELDS = {"trace", "version", "encoding", "result_error", "writable", "readonly"}


def exact_index(value):
    return type(value) is int and 0 <= value <= 255


def matches(facts, checked):
    if type(checked) is not IndependentChecks or not all(v is True for v in vars(checked).values()):
        return False
    if type(facts) is not dict or facts.keys() != FIELDS:
        return False
    if type(facts["version"]) is not int or facts["version"] != 0:
        return False
    if (type(facts["encoding"]) is not str or facts["encoding"] != "compiled"
            or facts["result_error"] is not None):
        return False
    for name, agreed in (("writable", WRITABLE), ("readonly", READONLY)):
        rows = facts[name]
        if type(rows) is not tuple or rows != agreed or any(type(r) is not str for r in rows):
            return False
    keys = STATIC + facts["writable"] + facts["readonly"]
    if len(set(keys)) != len(keys) or len(keys) > 256:
        return False

    def bound(index, role):
        return exact_index(index) and index < len(keys) and keys[index] == role

    # Only one nonempty group in this narrowly defined fixture class.
    groups = facts["trace"]
    if type(groups) is not tuple or len(groups) != 1:
        return False
    group = groups[0]
    if type(group) is not dict or group.keys() != {"outer_position", "calls"}:
        return False
    i = group["outer_position"]
    if not exact_index(i) or i >= len(OUTER_ROLES) or OUTER_ROLES[i] != "audited swap":
        return False
    calls = group["calls"]
    if type(calls) is not tuple or not 2 <= len(calls) <= 8:
        return False

    # The projection contains the full ordered height sequence. Only the two
    # target roles and independently cleared unrelated calls are in scope.
    ancestors = ["audited swap"]
    purchases = creates = 0
    for row in calls:
        core = {"stackHeight", "role", "program_role"}
        if type(row) is not dict or not core <= row.keys():
            return False
        h = row["stackHeight"]
        if type(h) is not int or not 2 <= h <= min(4, len(ancestors) + 1):
            return False
        del ancestors[h - 1:]
        parent = ancestors[-1]
        kind = row["role"]
        if type(kind) is not str or parent == "ordinary creation":
            return False
        if kind == "exact quote v2 buy":
            if (row.keys() != core | {"payer_role", "pool_role", "tracker_role"}
                    or h != 2 or parent != "audited swap"
                    or not bound(row["program_role"], "venue")
                    or not bound(row["pool_role"], "pool")
                    or not bound(row["payer_role"], "payer")
                    or not bound(row["tracker_role"], "tracker")):
                return False
            purchases += 1
        elif kind == "ordinary creation":
            if (row.keys() != core | {"funding_role", "recipient_role", "new_owner",
                                      "account_count", "declared_amount", "space_consistent"}
                    or h != 3 or parent != "exact quote v2 buy"
                    or not bound(row["program_role"], "system")
                    or not bound(row["funding_role"], "payer")
                    or not bound(row["recipient_role"], "tracker")
                    or type(row["new_owner"]) is not str or row["new_owner"] != "venue"
                    or type(row["account_count"]) is not int or row["account_count"] != 2
                    or type(row["declared_amount"]) is not int
                    or not 0 < row["declared_amount"] < 2**64
                    or row["space_consistent"] is not True):
                return False
            creates += 1
        elif kind == "unrelated":
            if (row.keys() != core | {"cleared"} or row["cleared"] is not True
                    or not bound(row["program_role"], "helper")):
                return False
        else:
            return False
        ancestors.append(kind)
    return purchases == creates == 1


def describe(facts, checked):
    """Accept symbolic fixture types only. Either text leaves the decision refused."""
    return REPORT_ONLY if matches(facts, checked) else NO_DETAIL
