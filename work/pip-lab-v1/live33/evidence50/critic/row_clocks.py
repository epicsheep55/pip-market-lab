"""Identity and timestamps cannot replace independent quantity evidence."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[1]


def normalized(case):
    # An invented projection only. No assumption about a production parser.
    record = case["receipt"]
    pair = record["pair"]
    market = record["market"]
    target = market["rows"][market["selected"]]
    return dict(scan=target["i"], asset=target["asset"], pool=target["pool"],
                profile=pair["profile"], amount=pair["buy"]["units_in"],
                reader_status=case["response"], reviewed_at=record["review"],
                market_review=case["market_review"], pair_review=case["pair_review"],
                quote_at=pair["buy"]["received"], exit_quote_at=pair["sale"]["received"])


def proof():
    assess = run_path(str(ROOT / "acceptance.py"))["assess"]
    original = run_path(str(ROOT / "fiction.py"))["inputs"]()
    original.update(paper=None, cost_review=False)
    # No later cost record or paper example can supply a missing quantity.
    del original["receipt"]["costs"]
    row = normalized(original)
    quantity = original["receipt"]["pair"]["buy"]["minimum"]
    if quantity != original["receipt"]["pair"]["sale"]["units_in"] or quantity <= 0:
        raise AssertionError("Expected matching, positive fictional units")
    results = {}
    for label, side, field, replacement in (
        ("matched", None, None, None),
        ("missing_minimum", "buy", "minimum", None),
        ("missing_reverse_quantity", "sale", "units_in", None),
        ("substituted_reverse_quantity", "sale", "units_in", quantity-1),
    ):
        case = deepcopy(original)
        pair = case["receipt"]["pair"]
        if side:
            if replacement is None:
                del pair[side][field]
            else:
                pair[side][field] = replacement
        if normalized(case) != row:
            raise AssertionError("The target, reported review or clocks changed")
        result = assess(case)
        expected = label == "matched"
        if (result["approved_scan_example"] is not True
                or result["paired_receipts_example"] is not expected
                or result["stage"] != (3 if expected else 2)
                or result["actual_source_authenticated"] is not False
                or result["official"] != 1 or result["verified_trades"] != 0
                or result["credit_added"] != 0 or result["live_authority"] is not False):
            raise AssertionError((label, result))
        results[label] = dict(minimum=pair["buy"].get("minimum"),
                              reverse_units=pair["sale"].get("units_in"),
                              hypothetical_pair=result["paired_receipts_example"])
    return dict(checks=len(results), same_fictional_row=row, evidence=results,
                decision="The same two timestamps do not establish an exact positive minimum or matching reverse input.",
                disproof="The reader and review labels agree in all four fixtures. Only 993 paired with 993 passes the fictional receipt check.",
                scope="Synthetic evidence loss only. No claim about which records a real parser accepts.",
                official=1, verified_trades=0, live_authority=False)
