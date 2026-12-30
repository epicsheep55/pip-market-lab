"""Candidate-level evidence distinctions for PIP-332. Only fictional cases."""
from pathlib import Path
from runpy import run_path

ROOT = Path(__file__).resolve().parents[1]
inputs = run_path(str(ROOT / "fiction.py"))["inputs"]
assess = run_path(str(ROOT / "acceptance.py"))["assess"]


def proof():
    rows = []
    def test(event, reader, dispatch, price, safety, stop, expect, **options):
        case = inputs()
        case["paper"] = None
        edits = options.pop("edit", None)
        case.update(options)
        if edits:
            edits(case["receipt"])
        got = assess(case)
        actual = (got["stage"],got["quote_state"])
        if (actual != expect or got["official"] != 1 or got["close_state"] != "withheld"
                or any(got[key] for key in ("credit_added","verified_trades","ready",
                                             "actual_source_authenticated","live_authority"))):
            raise AssertionError((event, got))
        if dispatch is True and reader is not True:
            raise AssertionError("Dispatch needs a reader handoff")
        rows.append(dict(case=event,requested=reader,http_observed=dispatch,price=price,
                         safety=safety,limit=stop,exercise_step=actual[0],diagnostic=actual[1]))
    # Pre-reader refusals have no positive pair. Demand and provider health
    # remain unknown without evidence of the complete candidate population.
    test("unknown_population",None,None,"unknown","unknown","No complete record.",
         (1,"demand_unknown"),demand="unknown",response="unknown",reviewed=False)
    test("complete_no_demand",False,False,"none","not_applicable","No candidate required pricing.",
         (1,"not_needed"),demand="none",response="not_requested",market_review=False)
    test("missing_risk_report",False,False,"none","missing","Local safety stop. No outage attribution.",
         (1,"demand_unknown"),demand="unknown",response="not_requested",providers="unknown")
    test("documented_safety_refusal",False,False,"none","rejected","Preserve the safety refusal.",
         (1,"not_needed"),demand="none",response="not_requested",market_review=False)
    for event, dispatched, response, limit, state in (
        ("reader_reached",None,"unknown","Dispatch evidence absent.","unknown"),
        ("reader_local_refusal",False,"skipped","The reader did not send a request.","required_but_skipped"),
        ("entry_refused",True,"rejected","No paired price.","rejected"),
        ("sale_timeout",True,"timeout","No confirmed sale receipt.","timeout"),
        ("one_leg",True,"one_way","A buy alone cannot establish a return.","one_way"),
    ):
        test(event,True,dispatched,"none","unconfirmed",limit,(1,state),
             market_review=False,response=response,earlier_pair=True)
    test("independent_reference",False,False,"reference","unconfirmed",
         "Transport evidence for a different request only.",(1,"unconfirmed"),source="probe")
    test("covered_summary",True,None,"summary","unconfirmed",
         "The individual pair was not retained.",(1,"unconfirmed"),source="summary")
    test("safety_unavailable",True,True,"pair","missing",
         "A separate priced example cannot waive missing safety.",(1,"paired"),providers="outage")
    test("veto_with_pair",True,True,"pair","rejected","Do not clear a veto with a price.",
         (1,"paired"),edit=lambda x:x["market"]["rows"][1].update(macro_yes=False,veto=True))
    test("expired_at_review",True,True,"expired","accepted",
         "Approved market only. Prior pair has expired.",(2,"time_invalid"),
         edit=lambda x:x["pair"]["buy"].update(expiry=x["review"]))
    test("other_amount",True,True,"other_amount","accepted",
         "A quote for 82 cents is not a 50 cent receipt.",(2,"wrong_size"),
         edit=lambda x:x["pair"]["buy"].update(units_in=820000))
    test("pair_review_absent",True,True,"pair","accepted",
         "A diagnostic quote still needs independent review.",(2,"paired"),pair_review=False)
    test("reviewed_pair",True,True,"pair","accepted","Bound costs absent.",
         (3,"paired"),cost_review=False)
    test("costs_reviewed",True,True,"pair","accepted","No profile-specific trial.",
         (4,"paired"))
    return dict(checks=len(rows),fictional=True,
                units="Candidate checks, never counts of provider calls. Null means unknown.",
                requested_definition="The candidate reached the entry reader, even if stopped locally.",
                official=1,verified_trades=0,credit_added=0,live_authority=False,cases=rows)
