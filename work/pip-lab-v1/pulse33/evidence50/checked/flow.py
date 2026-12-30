"""Apply the real decision and response functions to in-memory, synthetic data only."""
from copy import deepcopy
from datetime import datetime,timezone
from types import SimpleNamespace


def test(env,fixtures):
    # Only two downstream doubles. The study reader's quote/news projections, tool validation,
    # market-time conversion and final evaluate function are the exact pinned statements.
    sec=10**9
    clock=env["market_time"]
    now=clock("2031-02-03T16:00:00.000000000Z")
    def stamp(ns):
        t,frac=divmod(ns,sec)
        return datetime.fromtimestamp(t,timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.")+f"{frac:09d}Z"
    def parser(quote,seen):
        q=quote["quotes"]["TEST"]
        required={"ap","bp","t","as","bs"}
        if not required.issubset(q) or any(q.get(k) is None for k in required):
            return dict(rows=[{"symbol":"TEST","status":"missing"}],requested=1,received=1)
        return dict(requested=1,received=1,rows=[dict(symbol="TEST",bid=str(q["bp"]),ask=str(q["ap"]),
                    status="recent IEX",age_ms=(seen-clock(q["t"]))//1000000,source_utc=q["t"])])
    def news(page,a,b):
        return dict(tags={"TEST":1},observed=len(page["news"]),unrelated=0,complete_page=not page["more"])
    env.update(stamp=stamp,clock=clock,symbols=["TEST"],screen={"news":news},rules={"parse_quotes":parser},sum=sum)
    root={"quotes":{"TEST":{"ap":100.125,"bp":99.875,"as":2,"bs":1,"ax":"V","bx":"V",
                            "t":stamp(now-5*sec),"c":["R"]}}}
    article={"news":[{"id":17,"symbols":["TEST"],"source":"benzinga",
                       "created_at":stamp(now-2*sec),"updated_at":stamp(now-sec)}]}
    tools={k:fixtures["desc"](k) for k in env["ALLOWED"]}
    require=fixtures["require"]
    out={}
    def run(name,quotes=None,newspage=None,pro=now-30*sec,checked=now-sec,received=now-sec,
            opened=True,schemas=None):
        if schemas is None:schemas=tools
        data={"get_news":newspage if newspage is not None else article,
              "get_stock_latest_quote":quotes if quotes is not None else root}
        trace=[]
        def request(method,params):
            k=params["tool"]
            require(method=="mcpServer/tool/call" and params["server"]==fixtures["MARKET"] and k in data)
            trace.append(k)
            return {"structuredContent":{"_alpaca_mcp_security":{"tool_name":k},"data":data[k]}}
        def evaluate():
            news_doc=env["read"](request,"TEST",schemas,"get_news",{})
            quote_doc=env["read"](request,"TEST",schemas,"get_stock_latest_quote",{})
            return env["evaluate"](quote_doc,news_doc,received,now,pro,checked,opened)
        status,result=fixtures["outcome"](evaluate)
        if result is not None:
            require(result["research_only"] is True and result["trade_candidates"]==[] and
                    type(result["orders"]) is int and result["orders"]==0)
            row=result["rows"][0]
            require((result["research_prices"]==1)==(row["status"]=="research price"))
            state=row["status"]
            if row["tags"] is None:state+="; tags withheld"
            if name=="boundary":env["clean_output"]=deepcopy(result)
            if "hidden_" in name and state=="research price":require(result==env["clean_output"])
        else:state=status
        out[name]=state
        require(trace==["get_news","get_stock_latest_quote"][:len(trace)])
    run("boundary")
    run("closed",opened=False)
    run("bad_open_type",opened=1)
    run("clock_late_1ns",pro=now-30*sec-1)
    run("clock_future_1ns",pro=now+1)
    run("news_after_quote",received=now+1)
    run("news_before_check",received=now-sec-1)
    run("news_incomplete",newspage=dict(article,next_page_token="MORE"))
    run("news_malformed_page",newspage=dict(article,next_page_token=False))
    for label,mutation in [
        ("quote_late_1ns",{"t":stamp(now-5*sec-1)}),("quote_future_1ns",{"t":stamp(now+1)}),
        ("spread_high",{"ap":100.126,"bp":99.874}),("spread_inside",{"ap":100.12,"bp":99.88})]:
        q=deepcopy(root)
        q["quotes"]["TEST"].update(mutation)
        run(label,q)
    for key,bad in [("error","invented"),("errorCode",42),("ERROR_message","invented"),
                    ("isError",True),("ok",False),("status",500),("data",{"metadata":[{"error":42}]}),
                    ("hasErrors",True),("provider_error","invented"),("http_status",500),("error_detail","invented")]:
        q=deepcopy(root)
        q["quotes"]["TEST"][key]=bad
        run("hidden_quote_"+key,q)
        n=deepcopy(article)
        n["news"][0][key]=bad
        run("hidden_news_"+key,newspage=n)
    for name,schema in (("array_type",{"type":"array"}),("array_properties",{"properties":[]}),
                        ("required_string",{"required":"missing"}),("empty_news_schema",{})):
        t=deepcopy(tools)
        t["get_news"]["inputSchema"]=schema
        run("mock_"+name,schemas=t)
    require(out["boundary"]==out["spread_inside"]=="research price")
    require(out["closed"]=="market closed" and out["spread_high"]=="over 25 bp")
    require(out["news_incomplete"]=="research price; tags withheld")
    require(out["quote_late_1ns"]==out["quote_future_1ns"]=="over 5 seconds")
    require(all(out[k]=="validation_refusal" for k in ("clock_late_1ns","clock_future_1ns",
                                                       "news_after_quote","news_before_check","bad_open_type")))
    return out
