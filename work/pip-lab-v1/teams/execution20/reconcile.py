"""PIP-162. Reconcile one self-contained invented spot lot. Never submits orders."""
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from cost_boundary.cash import reconcile as cash_ledger
from quantity.ledger import reconcile as inventory_ledger
from quote_age.check import assess as quote_check

OPENING = 8_000_000_000
PRINCIPAL = 620_000_000
MAX_AGE_MS = 3_000
FIELDS = {"synthetic", "opening", "deposit", "rent_locked", "rent_returned",
          "ending_cash", "votes", "quote", "submission", "entry", "exits"}
MONEY = ("gross", "platform", "network", "cash")
REPORT = ("id", "kind", "requested", "filled")
ENTRY = {"id", "qty", "at_ms", *MONEY}
EXIT = {"at_ms", *REPORT, *MONEY}


def ballot(votes, cutoff):
    """The role indices are synthetic. A final tally alone cannot time a vote."""
    result = dict(status="invalid_ballot", yes=None, tenth_ms=None, last_ms=None)
    if type(votes) is not list or len(votes) != 12:
        return result
    roles = {}
    for row in votes:
        if type(row) is not list or len(row) != 3:
            return result
        role, answer, when = row
        if (type(role) is not int or not 0 <= role < 12
                or role in roles or type(answer) is not bool):
            return result
        roles[role] = answer, when
    yes = sum(answer for answer, _ in roles.values())
    result["yes"] = yes
    if (type(cutoff) is not int or cutoff < 0
            or any(type(t) is not int or t < 0 for _, t in roles.values())):
        return dict(result, status="missing_vote_clock")
    accepted = sorted(t for answer, t in roles.values() if answer)
    result["tenth_ms"] = accepted[9] if yes >= 10 else None
    result["last_ms"] = max(t for _, t in roles.values())
    if result["last_ms"] > cutoff:
        return dict(result, status="late_ballot")
    if not all(roles[n][0] for n in (0, 1)):
        return dict(result, status="veto")
    if not all(roles[n][0] for n in range(2, 8)):
        return dict(result, status="missing_required_yes")
    return dict(result, status="ok" if yes >= 10 else "too_few_yes")


def evaluate(case):
    """A report is a claim to check. Outcomes are synthetic, never permissions."""
    trace = {}

    def unknown(reason):
        return dict(status="unknown", reason=reason, cash=None, realized=None,
                    remaining=None, rent_held=None, spendable_change=None,
                    spendable_status="unknown", trace=trace)

    if type(case) is not dict or case.keys() != FIELDS or case["synthetic"] is not True:
        return unknown("unsupported_record")
    if type(case["opening"]) is not int or case["opening"] != OPENING:
        return unknown("opening_mismatch")
    quote = case["quote"]
    trace["quote"] = quote_check(quote)
    decision = quote.get("decision_ms") if type(quote) is dict else None
    trace["ballot"] = ballot(case["votes"], decision)
    vote_state = trace["ballot"]["status"]
    price_state = trace["quote"]["status"]
    if price_state == "ok" and (quote["max_age_ms"] != MAX_AGE_MS
                                or quote["expected"] != PRINCIPAL):
        price_state = "policy_mismatch"
    gate = vote_state if vote_state != "ok" else price_state
    trace["gate"] = gate
    sub = case["submission"]
    if type(sub) is not str or sub not in ("none", "refused", "filled", "unknown"):
        return unknown("invalid_submission")
    trace["submission"] = sub
    if sub == "unknown":
        return unknown("unresolved_submission")
    if type(case["ending_cash"]) is not int:
        return unknown("missing_ending_cash")
    entry, exits = case["entry"], case["exits"]
    if sub in ("none", "refused"):
        if (entry is not None or exits != [] or case["ending_cash"] != OPENING
                or any(type(case[key]) is not int or case[key] != 0
                       for key in ("rent_locked", "rent_returned", "deposit"))):
            return unknown("contradictory_no_trade")
        why = "refused" if sub == "refused" else gate if gate != "ok" else "no_submission"
        return dict(status="no_trade", reason=why, cash=OPENING, realized=None,
                    remaining=0, rent_held=0, spendable_change=0,
                    spendable_status="no_trade", trace=trace)
    if gate != "ok":
        return unknown("fill_after_" + gate)
    if type(entry) is not dict or entry.keys() != ENTRY:
        return unknown("entry_fields")
    if entry["qty"] != quote["requested"] or entry["gross"] != quote["current"]:
        return unknown("entry_mismatch")
    previous = entry["at_ms"]
    if type(previous) is not int or previous < quote["checked_ms"]:
        return unknown("entry_time")
    if type(exits) is not list:
        return unknown("missing_exit_history")
    reports, money_events = [], []
    for event in exits:
        if type(event) is not dict or event.keys() != EXIT:
            return unknown("exit_fields")
        if type(event["at_ms"]) is not int or event["at_ms"] <= previous:
            return unknown("exit_time")
        previous = event["at_ms"]
        if event["id"] == entry["id"]:
            return unknown("reused_entry_id")
        reports.append({key: event[key] for key in REPORT})
        if event["kind"] == "fill":
            money_events.append(dict(id=event["id"], qty=event["filled"],
                                     **{key: event[key] for key in MONEY}))
        elif any(type(event[key]) is not int or event[key] != 0 for key in MONEY):
            return unknown("cash_without_fill")
    inventory = inventory_ledger(entry["qty"], reports)
    trace["inventory"] = inventory
    if inventory["status"] == "unknown":
        return unknown(inventory["reason"])
    financial_entry = {key: value for key, value in entry.items() if key != "at_ms"}
    book = cash_ledger(OPENING, case["deposit"], case["rent_locked"],
                       case["rent_returned"], financial_entry, money_events)
    if book["status"] == "unknown":
        return unknown(book["reason"])
    if book["sold"] != inventory["sold"] or book["remaining"] != inventory["remaining"]:
        return unknown("independent_inventory_mismatch")
    if case["ending_cash"] != book["cash"]:
        return unknown("ending_cash_mismatch")
    # The open basis conserves book cost. It is not the price of the unsold lot.
    if (case["ending_cash"] + book["rent_held"] + book["basis_open"]
            - case["deposit"] - OPENING != book["realized"]):
        return unknown("unbalanced_ledger")
    return dict(book, trace=trace)
