"""Use the pinned artificial execution fixture, including its inert decoder.
Record test-only fields at decoding and exit from the isolated measurement.
"""
import ast
from hashlib import sha256
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
D = run_path(str(HERE.parent/"diagnostic.py"))
need = D["need"]
FIX = HERE.parents[1]/"execution/fixture.py"
PIN = "e31c5b4a952da0fee20538d9a52b2341720a4a564aa652a38c8f230416ec4e10"


def instrument():
    raw = FIX.read_bytes()
    need(sha256(raw).hexdigest()==PIN)
    module = run_path(str(FIX))
    run, = [n for n in ast.parse(raw).body if getattr(n,"name","")=="run"]
    local = {n.name:n for n in run.body if isinstance(n,ast.FunctionDef)}
    parser = local["parse_stub"]
    parser.body.insert(-1,ast.parse("records.append(dict(decoded_out=out, decoded_minimum=m,"
                         "wire_minimum=int(data['otherAmountThreshold']),bps=slip,"
                         "wire_out=int(data['outAmount']),wire_in=int(data['inAmount'])))").body[0])
    measure, = [n for n in local["measure"].body if isinstance(n,ast.Try)]
    measure.finalbody.append(ast.parse("records[-1]['end']=tick()").body[0])
    records=[]
    module["records"]=records
    exec(compile(ast.fix_missing_locations(ast.Module([run],type_ignores=[])),"<inert meter>","exec"),module)
    return module["run"], records


def make(run, records, price, nominal):
    def edit(which, data):
        value=nominal[which=="exit"]
        data["outAmount"]=data["routePlan"][0]["swapInfo"]["outAmount"]=str(value)
        data["otherAmountThreshold"]=str((value*9925+9999)//10000)
    records.clear()
    item=run(edit=edit,price=price)
    if not item["full"]:
        return item["reason"]
    need(len(records)==2 and item["synthetic"] and not item["authority"] and item["decoder_stub"])
    # Virtual clock starts at 1000.0. Use integer ticks from the same synthetic
    # clock only to check assembly. Independent rollback examples are separate.
    def tick(x):
        return round(x*1_000_000_000)
    shared=dict(cycle=1,slot=1,run=object(),ticket=object(),source="build",
                asset=item["asset"],pool=item["pool"])
    legs=[]
    for i, name in enumerate(("entry","exit")):
        m=item[name]
        need(m["input"]==item["observed_inputs"][i] and m["at"]==item["sent"][i])
        need(m["expected"]==records[i]["decoded_out"])
        legs.append(dict(**shared,**records[i],side=name,phase="accepted",
                         debit=item["observed_inputs"][i],minimum=m["minimum"],
                         at=m["at"],at_ns=tick(m["at"]),end_ns=tick(records[i]["end"])))
    a,b=legs
    after=item["finished"]+1
    scan=dict(**shared,plan_amount=.5,reference_only=True,quote_full=True,quote_coverage=True,
              decimals=item["decimals"],price=item["price"],quote_usdc_price=item["usdc"],
              quote_status="Two-way quote checked",quote_pool=item["pool"],quote_mint_in_scope=item["asset"],
              quote_at=a["at"],exit_quote_at=b["at"],status_quote_at=a["at"],status_exit_quote_at=b["at"],
              entry_quote_raw=a["debit"],tokens_quote_raw=a["minimum"],return_quote_raw=b["minimum"],
              review_at=after,published_at=after+1,observed_at=after+2,
              review_ns=tick(after),published_ns=tick(after+1),observed_ns=tick(after+2))
    return scan,legs


def check():
    run, records=instrument()
    checks = changes = rejected = 0
    for price, nominal, side in ((1,(500000,496250),None),
                                 (1.5,(343333,511138),0),
                                 (1.5,(333460,511333),1)):
        scan,legs=make(run,records,price,nominal)
        actual=D["build_trace"](scan,legs)
        need(actual and actual["nominal_and_minimum_checked"])
        need(actual["both_clocks_matched"] and actual["quantity_matched"])
        need(set(actual)==set(D["invalid"]())|{"nominal_and_minimum_checked"})
        checks+=1
        for event in legs:
            for key in ("wire_in","wire_out","wire_minimum","decoded_minimum","decoded_out","bps"):
                event[key]+=1
                need(D["build_trace"](scan,legs) is None)
                event[key]-=1
                changes+=1
        if side is None:
            continue
        different=list(nominal)
        different[side]+=1
        leg=legs[side]
        need((different[side]*9925+9999)//10000==leg["minimum"])
        leg["wire_out"]=leg["decoded_out"]=different[side]
        # Negative control. Timings and guaranteed quantities remain identical.
        need(D["receipt"](scan,legs)["result"]=="pair")
        need(D["build_trace"](scan,legs) is None)
        error=make(run,records,price,different)
        need(error==("entry" if side==0 else "exit")+" preview outside the 3% market price limit")
        need(len(records)==side+1)
        rejected+=1
    return dict(synthetic_controls=checks, altered_fields_rejected=changes,
                minimum_collisions_rejected=rejected, actual_provider_observations=0,
                decoder_substituted=True,authorization=False)
