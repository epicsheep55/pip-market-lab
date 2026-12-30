"""Inject a single synthetic wall jump into the isolated public clock, not the system clock."""
from pathlib import Path
import inspect
import math
import runpy

C=runpy.run_path(str(Path(__file__).with_name("chain.py")))
P,T,N=C["P"],C["T"],C["N"]


def observe(rollback):
    refresh,client=P["experiment"](P["NEW"])
    harness=inspect.getclosurevars(refresh).nonlocals
    scope=harness["env"]
    client.changes={0:C["response"](7,7,N//4),1:C["response"](0,0,N//4)}
    memory=client.stream
    def shifted(*args,**kwargs):
        response=memory(*args,**kwargs)
        client.t += .250
        scope["time"].time=lambda:T+client.t-rollback
        return response
    client.stream=shifted
    try:
        scope["enrich_quotes"](client,harness["candidate"],P["Plan"]()).send(None)
    except StopIteration as done:
        c=done.value
    else:
        raise AssertionError("unexpected external wait")
    assert client.starts==[0,2100000000] and math.isclose(client.t,2.60)
    return c


def check():
    env=C["rules"]()
    stable=observe(0)
    step=observe(1.75)
    reversed_order=observe(2.25)
    assert stable.quote_full and step.quote_full and not reversed_order.quote_full
    assert reversed_order.quote_status=="exit expired round trip"
    assert step.quote_at==T and math.isclose(step.exit_quote_at-step.quote_at,.35,abs_tol=1e-6)
    assert env["quote_problem"](stable,P["Plan"](),T+61.5)=="Entry quote expired or missing"
    now=T+59.75
    assert not env["quote_problem"](step,P["Plan"](),now)
    fields=env["describe"](step,P["Plan"](),T+4)
    row=dict(at=T+4,cycle=1,source="live",quote_at=step.quote_at,exit_quote_at=step.exit_quote_at,**fields)
    status=C["A"]["summary"](env,T+5,row)
    assert env["_quote_state"](status,now,True,True,True,False)=="recent"
    assert env["_quote_state"](status,T+61.5,True,True,True,False)=="expired"
    return dict(synthetic_rollback=1.75, true_elapsed=61.5, recorded_wall_age=59.75,
                no_step="expired", backward_step="recent", larger_step="rejected pair",
                clock_adjustment_observed=False, authority=False)
