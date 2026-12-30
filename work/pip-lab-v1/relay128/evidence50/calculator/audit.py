"""PIP-436. Map PIP-437 to the recorded Step 1 prerequisites, offline."""
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3] / "progress50"
STEP = "evidence/round59/Result.json"
PAIR = "execution/round61/Results.json"
SOURCES = {
    STEP: "f26dafbbd94ebaa1a60b336964c79238d4c56df31edd2f95d0c211d8562e2375",
    PAIR: "011a70ad8c7a11a07ddf460ea2999a8e557dce2e7dc4188329d7537d19216df4",
    "ops/Sixteenth.json": "dea22a3dc0156e625f502b7022779f5296a52f661e2b3a262385a0fbfd30eef6",
    "ops/Seventeenth.json": "c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a",
}


def proof():
    """Check the sealed decisions. This module never evaluates quotes or receipts."""
    checked = []

    def require(label, condition):
        if not condition:
            raise ValueError(label)
        checked.append(label)

    data = {}
    for name, digest in SOURCES.items():
        raw = (ROOT / name).read_bytes()
        require(name, sha256(raw).hexdigest() == digest)
        data[name] = json.loads(raw)
    for source, seal in ((STEP, "ops/Sixteenth.json"), (PAIR, "ops/Seventeenth.json")):
        record = data[seal]
        require(seal + " linkage", record["inputs"][source] == SOURCES[source])
        require(seal + " credit", record["step_credit"] == record["verified_trades"] == 0
                and record["live_authority"] is False)

    step, pair = data[STEP], data[PAIR]
    require("study identities", step["task"] == "PIP-425" and pair["task"] == "PIP-429")
    require("official position", step["official"] == dict(
        credit_added=0, live_authority=False, market=[1, 4], paper=[0, 100]))
    saved = step["saved"]["all"]
    require("saved reviews", saved["rows"] == 60 and saved["preliminary"] == 8
            and saved["approved"] == saved["usable"] == 0)
    stages = step["step_one"]["stages"]
    require("credit order", [x["check"] for x in stages] == [2, 3, 4])
    require("market first", stages[0]["additional"] == [
        "reviewed_market", "identity", "first_in_order", "within_90s",
        "migration", "rug_guard", "macro_chief", "no_veto"])
    require("pair prerequisite", stages[1]["additional"] == [
        "same_scan", "unique_refs", "exact_500000", "minimum_lot",
        "supported_routes", "quote_times", "independent_pair_review"])
    require("cost review separate", stages[2]["additional"] == [
        "independent_cost_review", "complete_expenses", "cap_620000", "recovery_95",
        "recorded_net_sale"])
    rehearsal = step["rehearsal"]
    cases = rehearsal["scenarios"]
    require("invented completion", rehearsal["mode"] == "fictional"
            and cases["complete invented chain"] == [4, "fictional_complete"])
    for name, expected in (
        ("claimed verification", [1, "unsupported"]),
        ("pair supplied before market review", [1, "unbound_market"]),
        ("different lot", [2, "incomplete_pair"]),
        ("impossible receipt", [2, "incomplete_pair"]),
        ("unrelated cost receipt", [3, "incomplete_costs"]),
    ):
        require(name, cases[name] == expected)

    records = pair["compared"]
    require("fictional scope", pair["synthetic_only"] is True and pair["live_authority"] is False
            and pair["official_credit"] == pair["new_price_observations"] == pair["verified_trades"] == 0)
    require("matched reference", pair["buy_minimum_units"] == "992600"
            and records["unchanged"]["strict_pair"] is True
            and records["unchanged"]["clean_binding"] is True)
    for name, request, echo, standalone in (
        ("sale_echo_plus_one", "992600", "992601", False),
        ("sale_request_and_echo_minus_one", "992599", "992599", True),
    ):
        r = records[name]
        require(name + " evidence", (r["sale_request_raw"], r["sale_echo_raw"]) == (request, echo)
                and r["leg_checks_alone"] is standalone)
        require(name + " outcome", r["strict_pair"] is False and r["clean_binding"] is False
                and r["native_macro"] == "NO" and r["copied_summary_macro"] == "YES")

    return {
        "decision": "Keep Step 1 at 1/4 and fresh paper sales at 0/100. PIP-437 tests the pair requirement for 3/4. A diagnostic may inform Macro before approval, but credit still requires the first independently confirmed market.",
        "disproof": "A sale request and response agreed on 992,599 units and passed separate checks. The buy minimum was 992,600. Both altered pairs failed, even though copying a clean summary could produce a YES. The complete fictional chain also earned zero real credit.",
        "next_test": "Have PIP-437 challenge a matched fictional pair with a changed receipt link while preserving the quantities. Require the original to pass and the substitution to fail. Keep actual credit blocked until independent evidence links the same first qualifying market, both receipts and costs.",
        "checks": len(checked),
        "claims": {
            "step": step["official"]["market"], "paper": step["official"]["paper"],
            "step_credit": step["official"]["credit_added"], "live_authority": False,
            "dependency": 3, "prior_required": 2, "cost_review": 4,
            "pair_conditions": stages[1]["additional"], "untrusted_complete": cases["complete invented chain"],
            "wrong_lot": cases["different lot"], "unbound_pair": cases["pair supplied before market review"],
            "one_unit_failures": sorted(k for k, r in records.items() if not r["strict_pair"]),
            "new_price_observations": pair["new_price_observations"],
        },
    }
