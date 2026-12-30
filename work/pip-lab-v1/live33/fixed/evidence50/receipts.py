"""Interpret fixed synthetic receipts. Do not execute or combine peer pipelines."""
from hashlib import sha256
from pathlib import Path
import json

LIVE=Path(__file__).resolve().parents[2]
PINS={
    "fixed/Brief.md":"dd9d40248324e2fc8001079bcc65480900c53d1c5b0606a4265858c23444a9d1",
    "field/evidence50/Result.json":"9b0e62d55dc31fd207ea1a2c8445ee8761f4d8a115e772a1892ddab932ea88b5",
    "fixed/execution/Result.json":"fc9d1a87849c53dda1cee601174da0ec6afa853c180d92cbcc8fd3d2d7a17d8c",
    "fixed/dataset/Proof.json":"df1398513a5a156515122aa5170b17fbb1435072fd5f7a346fbf55e5d661d0f6",
    "fixed/ideas/lead/Result.json":"a71d8edd100dc77d11c8adb364ee376f67f29ccd067dd51e6a0834d9dd9fdf70",
    "operator/trial02/data/entry_quotes.py":"2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
    "operator/trial02/data/route_preview.py":"efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b"
}


def read():
    files={}
    for name,digest in PINS.items():
        source=LIVE/name
        data=source.read_bytes()
        if source.resolve()!=source or sha256(data).hexdigest()!=digest:
            raise ValueError("Reviewed file changed "+name)
        files[name]=json.loads(data) if name.endswith(".json") else data.decode("utf-8")
    return files


def exercise(record):
    """Map invented requests to a single hypothetical key. Never impute a later receipt."""
    assert record["synthetic"] and record["decoder_stub"] and not record["authority"]
    packet=dict(mode="synthetic",selection="fixed_build",cycle=1,slot=1,legs=[])
    assert len(record["sent"])==len(record["observed_inputs"])
    for i,units in enumerate(record["observed_inputs"]):
        leg=dict(cycle=1,slot=1,side=("entry","sale")[i],profile_units=500000,
                 source="build",bps=75,units=units)
        packet["legs"].append(leg)
        body=record[("entry","exit")[i]]
        if body is None:
            assert not record["full"] and len(record["sent"])==i+1
            assert "Impact 1.01%" in record["reason"]
            leg.update(status="refused")
        else:
            assert body["at"]==record["sent"][i] and body["input"]==units
            assert 0<=record["finished"]-body["at"]<=60
            # The producer uses a stub. These positive identity and route
            # assumptions are solely the declarations of this artificial case.
            leg.update(receipt=i+1,minimum=body["minimum"],status="observed",
                       identity_matched=True,valid_at_review=True,route_supported=True)
    if record["full"]:
        buy,sale=record["sent"]
        packet.update(timing_verified=0<=sale-buy<=12)
    return packet


def proof(assess):
    inputs=read()
    base=inputs["field/evidence50/Result.json"]
    assert base["milestone"]==[1,4] and base["fresh_sales"]==[0,100]
    assert "_SLIP = 74 " in inputs["operator/trial02/data/entry_quotes.py"]
    assert "SLIP = 75 " in inputs["operator/trial02/data/route_preview.py"]
    execution=inputs["fixed/execution/Result.json"]
    dataset=inputs["fixed/dataset/Proof.json"]
    ideas=inputs["fixed/ideas/lead/Result.json"]
    assert not execution["observed_provider_pairs"] and execution["synthetic"]
    assert ideas["artificial"] and not ideas["route_observed"]
    # An anonymous projection can preserve a refusal label. It cannot provide
    # the complete original request context required for authenticated review.
    projection=dataset["synthetic_projection_example"]
    assert projection["entry_called"] and not projection["exit_called"]
    assert projection["result"]=="refused" and projection["leg"]=="entry"
    assert projection["entry_units"]==500000 and projection["source"]=="build"
    assert not projection["quantity_matched"] and not projection["both_clocks_matched"]
    assert not dataset["projection_checks"]["actual_observations"]
    assert assess(projection)["first_stop"]=="unrecognized_input"
    assert "macro" not in projection and "veto" not in projection and "bps" not in projection
    # The diagnostic flags and illustrative Build example are independent
    # examples. Neither can fill in a missing fact for the other.
    examples=execution["examples"]
    packets={k:exercise(examples[k]) for k in ("buy_refused","sale_refused","pair")}
    stops={k:assess(x)["first_stop"] for k,x in packets.items()}
    assert stops==dict(buy_refused="entry_refused",sale_refused="sale_refused",pair="risk_unconfirmed")
    legs=packets["pair"]["legs"]
    assert legs[0]["minimum"]==legs[1]["units"]==496250
    assert legs[0]["units"]==500000 and legs[1]["minimum"]==492529
    # Compare like-sized mathematical examples only. A matching number is
    # not evidence of a single original market or a shared transaction.
    calm=next(z for z in ideas["original_votes"] if z["plan"]=="calm_50")
    outcomes={z["bps"]:z for z in calm["flat"]}
    assert calm["entry"]==500000 and set(outcomes)=={74,75}
    assert outcomes[75]["entry_min"]==legs[0]["minimum"]
    assert outcomes[75]["reverse_min"]==legs[1]["minimum"]
    assert all(z["macro"]=="NO" for z in outcomes.values())
    assert outcomes[74]["entry_min"]==496300 and outcomes[74]["reverse_min"]==492628
    veto=assess(dict(packets["pair"],macro="no",no_veto=False))
    assert veto["first_stop"]=="risk_rejection" and veto["diagnostic_pair"]
    assert veto["credit_added"]==veto["verified_trades"]==0 and not veto["live_authority"]
    return dict(artificial=True, execution_stops=stops, independent_refusal=projection["reason"],
                hypothetical_veto=veto["first_stop"], requested_bps={"order":74,"build":75},
                entry_raw=500000,order_lot=outcomes[74]["entry_min"],build_lot=outcomes[75]["entry_min"],
                order_return=outcomes[74]["reverse_min"],build_return=outcomes[75]["reverse_min"],
                source_assurance="Decoder simulated. No verified provider receipt or independent market.",
                observed_provider_pairs=0,market=base["milestone"],fresh_sales=base["fresh_sales"],
                archived_pair_compatible=False,credit_added=0,live_authority=False)
