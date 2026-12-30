"""Synthetic response headers and sequencing. All transport names are test doubles."""
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from types import SimpleNamespace as NS
import json, runpy

HERE = Path(__file__).resolve().parent
reader = runpy.run_path(str(HERE / "reader_test.py"))
STEPS = reader["STEPS"]


def checks(path, pin):
    env = reader["isolate"](path,pin)
    reader["extract"](path,pin,["leg"],env)
    now = 2_000_000
    def stamp(t):
        return format_datetime(datetime.fromtimestamp(t/1000, timezone.utc), usegmt=True)
    c = dict(mint="1"*31+"2",pair="1"*31+"3",quote_mint="stable")
    sample = reader["record"](c,True,400103)
    sample["priceImpact"]=0
    class HttpError(Exception):
        code=429
    class Reply:
        status=200
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def geturl(self):return "synthetic"
        def read(self,n):return self.payload[:n]
    def unique(pairs):
        obj=dict(pairs)
        assert len(obj)==len(pairs)
        return obj
    def synth(dates=None, obj=None, end=100, rate=False, raw=None):
        reply=Reply()
        reply.headers=NS(get_all=lambda name, default: dates if dates is not None else [stamp(now)])
        reply.payload=raw if raw is not None else json.dumps(obj or sample).encode()
        def provide(req, timeout):
            if rate: raise HttpError()
            return reply
        guards=[]
        times=iter((now,now+end,now+end))
        env.update(Request=lambda *args,**kwargs: None, url=lambda *a:"synthetic",
                   ms=lambda:next(times), build_opener=lambda _:NS(open=provide),
                   NoRedirect=lambda:None, f=NS(disarmed=lambda:guards.append(True),unique=unique),
                   HTTPError=HttpError,json=json)
        leg=env["leg"](c,True,400103,now)
        assert len(guards)==2
        return leg
    results={}
    for name,dates,ok in (
        ("now",[stamp(now)],True), ("lower",[stamp(now-12000)],True),
        ("upper",[stamp(now+1000)],True), ("old",[stamp(now-13000)],False),
        ("future",[stamp(now+2000)],False), ("missing",[],False),
        ("duplicate",[stamp(now)]*2,False), ("invalid",["invalid"],False),
        ("no_zone",[stamp(now)[:-4]],False)):
        r=synth(dates)
        results["date_"+name] = r["ok"] is ok and r["response_date_ok"] is ok
    for name,kwargs in (
        ("http429",dict(rate=True)),("body429",dict(obj=dict(sample,errorCode=429))),
        ("rate_message",dict(obj=dict(sample,message="Too many requests"))),
        ("transaction",dict(obj=dict(sample,transaction="dummy"))),
        ("duplicate_key",dict(raw=b'{"x":1,"x":1}')),("invalid_number",dict(raw=b'{"x":NaN}'))):
        r=synth(**kwargs)
        results["stop_"+name]=r["ok"] is False and env["stopped"](r)
    results["at_pair_end"]=synth(end=12000)["ok"] is True
    results["past_pair_end"]=synth(end=12001)["reason"]=="expired"
    for key, change, must_stop in (
        ("error_status_code",dict(statusCode=500),False),
        ("error_status",dict(status="error"),False),
        ("rate_status",dict(status="rate_limit"),True),
        ("rate_code",dict(errorCode="RATE_LIMIT"),True),
        ("fee_amount",dict(platformFee=dict(feeBps=0,amount="1000")),False),
        ("instructions",dict(swapInstructions=["dummy"]),True)):
        r=synth(obj=dict(sample,**change))
        results[key] = r["ok"] is False and (not must_stop or env["stopped"](r))
    for age, calls_expected in ((120000,0),(119999,1),(117250,1),(117249,2)):
        values=[now+1]
        calls=[]
        def synthetic_leg(c,buy,q,decision):
            calls.append((buy,q))
            values[0]+=100
            return dict(ok=True,minimum=4567,input=q,end_ms=values[0]-now)
        env.update(ms=lambda:values[0],time=NS(sleep=lambda s:values.__setitem__(0,values[0]+2650)),
                   leg=synthetic_leg)
        r=dict(i=0,eligible=True,sale_ms=age,size=165,tier_bps=500)
        status=env["perform"](dict(decision_ms=now,rows=[r]),[dict(evidence=c)])
        results["aged_sale_"+str(age)] = len(calls)==calls_expected and (
            status=="indicative_pair" if calls_expected==2 else status=="sale_evidence_expired")
    return {"tested":len(results),"passed":sum(results.values()),
            "failures":[key for key,val in results.items() if not val],"real_prices":0}


if __name__=="__main__":
    second=checks(STEPS/"market/second-review.txt",reader["NEXT"])
    current=checks(STEPS/"market/observe_pair.py",reader["CURRENT"])
    print(json.dumps(dict(second=second,current=current)))
    assert len(second["failures"])==6 and not current["failures"]
