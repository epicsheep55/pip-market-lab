"""Challenge one fixed synthetic paper lot. Compare the original and a supplied correction."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


HERE = Path(__file__).resolve().parent
ORIGINAL = "c4a9ec01442e2abb93f397579e1210e72d90e559bfe647cee96c82bf4a36fedf"


def proof(check=None):
    path = HERE.parent / "witness.py"
    if sha256(path.read_bytes()).hexdigest() != ORIGINAL:
        raise ValueError("original witness changed")
    source = run_path(str(path))
    original = check is None
    evaluate = source["check"] if original else check
    fixture, archive = source["example"]()
    debit = archive["entry"]["debit"]
    checks = 0
    gaps = []

    def require(ok, detail):
        nonlocal checks
        if not ok:
            raise ValueError(detail)
        checks += 1

    def attempt(name, case, records):
        output = evaluate(case, records)
        require(output["fictional"] is True and output["authenticated"] is False
                and output["live_authority"] is False
                and output["verified_trades"] == output["credit_added"] == 0, name + " scope")
        if name != "positive":
            require(output["net"] is output["closing_cash"] is None
                    and output["state"] != "matched_example", name + " release")
        return output

    def unresolved(name, case, records):
        output = attempt(name, case, records)
        if output["protected_debit"] != debit or output["state"] == "duplicate":
            gaps.append(name)
        require(output["protected_debit"] in (None, debit), name + " contradictory exposure")

    def changed_claim(**changes):
        return dict(fixture, paper=dict(fixture["paper"], **changes))

    # Independent dollar arithmetic uses the entry and net sale records, not
    # the review's own recurrence or the mapper's reported cash result.
    entry, sale = archive["entry"], archive["sale"]
    net = Decimal(sale["net_credit"]).scaleb(-6) - Decimal(debit).scaleb(-6)
    final = Decimal("8.00") + net
    require(net == Decimal("-0.015826") and final == Decimal("7.984174"), "cash identity")
    result = attempt("positive", fixture, archive)
    require(result["state"] == "matched_example" and result["protected_debit"] == 0
            and Decimal(result["net"]).scaleb(-6) == net
            and Decimal(result["closing_cash"]).scaleb(-6) == final, "reported loss")

    buy = fixture["receipt"]["pair"]["buy"]
    require(buy["minimum"] != entry["lot"] and buy["units_in"] != entry["exact_input"],
            "distinct watch and paper amounts")
    attempt("watch profile", changed_claim(profile="screen74"), archive)
    attempt("watch lot", changed_claim(entry_units=buy["minimum"], exit_units=buy["minimum"]), archive)
    copied = deepcopy(archive)
    copied["entry"].update(exact_input=buy["units_in"], lot=buy["minimum"])
    copied["sale"]["lot"] = buy["minimum"]
    for key in ("entry", "sale"):
        body = json.dumps(copied[key], sort_keys=True, separators=(",", ":")).encode()
        copied["review"][key] = sha256(body).hexdigest()
    attempt("copied self-consistent records",
            changed_claim(entry_units=buy["minimum"], exit_units=buy["minimum"]), copied)

    duplicate = changed_claim(already_counted=True)
    prior = attempt("reviewed duplicate", duplicate, archive)
    require(prior["state"] == "duplicate" and prior["protected_debit"] is None,
            "no second charge on a fully reviewed duplicate")
    opened = changed_claim(exit_at=None, exit_units=None, exit_confirmed=False, credit=None)
    unresolved("missing_exit_print", opened, archive)
    unresolved("duplicate_open", dict(opened, paper=dict(opened["paper"], already_counted=True)), archive)
    for key in ("sale", "review"):
        absent = {k: v for k, v in archive.items() if k != key}
        unresolved("absent_" + key, fixture, absent)
        unresolved("null_" + key, fixture, dict(archive, **{key: None}))
        unresolved("duplicate_null_" + key, duplicate, dict(archive, **{key: None}))
    bad = deepcopy(archive)
    bad["review"]["reviewer"] = bad["review"]["observer"]
    unresolved("self_review", fixture, bad)
    unresolved("duplicate_self_review", duplicate, bad)
    unresolved("duplicate_conflicting_credit",
               changed_claim(already_counted=True, credit=sale["net_credit"] + 1), archive)
    unresolved("duplicate_conflicting_time",
               changed_claim(already_counted=True, expected_exit_at=sale["at"] + 1,
                             exit_at=sale["at"] + 1), archive)
    expected = ["absent_sale", "duplicate_null_sale", "absent_review", "duplicate_null_review",
                "duplicate_self_review", "duplicate_conflicting_credit", "duplicate_conflicting_time"]
    require(gaps == (expected if original else []), "protection gaps " + repr(gaps))
    return {
        "checks": checks,
        "variant": "original" if original else "supplied",
        "protection_gaps": gaps,
        "net_usdc": str(net),
        "closing_usdc": str(final),
        "decision": "Preserve a known debit until both the sale and review match. Repeated claims require exact agreement.",
        "disproof": "The original can hide exposure without posting cash. A copied watch lot or changed review cannot establish the paper close.",
        "next_test": "Apply the same challenges to the revised witness before reporting protection.",
        "limits": "One invented profile and lot only. The original failure list is a reproduction, not a passing safety result. No actual custody or funded price is verified.",
    }
