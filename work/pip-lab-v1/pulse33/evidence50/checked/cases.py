"""Invented market-only packet controls. All callbacks are pure local test doubles."""
from collections import Counter
from copy import deepcopy
from types import SimpleNamespace
import json

ERROR="INVENTED_FAILURE"
MARKET="alpaca-trading-paper"
TIME="2001-01-01T00:00:00Z"
CLOCK="get_clock"
NEWS="get_news"
QUOTE="get_stock_latest_quote"
MOVERS="get_market_movers"
PAPER_URL="https://paper-api.alpaca.markets/mcp"
CLEAN="accepted"
STOP="validation_refusal"
BROKEN="invalid_shape_exception"


def require(ok):
    if not ok: raise AssertionError("mock-only contract violated")


def encode(obj):
    return json.dumps(obj,separators=(",",":"),allow_nan=False)


def outcome(fn):
    try:
        return CLEAN,fn()
    except (ValueError,RuntimeError):
        return STOP,None
    except (TypeError,KeyError,AttributeError,IndexError):
        return BROKEN,None


def desc(k):
    return {"name":k,"inputSchema":{"type":"object","properties":{},"required":[]}}


def validate_settings(env):
    template={"name":MARKET,"enabled":True,"transport":{"url":PAPER_URL,"type":"streamable_http"},
              "enabled_tools":sorted(env["ALLOWED"]),"disabled_tools":[]}
    record={}
    def trial(label,paper=None,other=None):
        x={MARKET:template if paper is None else paper,
           "alpaca-trading":{"name":"alpaca-trading","enabled":False} if other is None else other}
        rows={k:SimpleNamespace(returncode=0,stdout=encode(v).encode("ascii")) for k,v in x.items()}
        record[label]=outcome(lambda:env["check_config"](rows))[0]
    trial("clean")
    tools=template["enabled_tools"]
    for tag,group in [
        ("enabled_reversed",tools[::-1]),("enabled_mapping",{n:False for n in tools}),
        ("enabled_null",None),("enabled_scalar","get_clock"),("enabled_list_of_objects",[desc(k) for k in tools]),
        ("enabled_duplicate",tools+[tools[0]]),("enabled_short",tools[:-1]),
        ("enabled_substituted",tools[:-1]+["unlisted"]),("enabled_extra",tools+["unlisted"])]:
        trial(tag,dict(template,enabled_tools=group))
    for tag,value in [("empty_mapping",{}),("zero",0),("empty_string",""),("conflict",[CLOCK]),("null",None)]:
        trial("disabled_"+tag,dict(template,disabled_tools=value))
    trial("disabled_absent",{k:v for k,v in template.items() if k!="disabled_tools"})
    for k,v in [("enabled",1),("error",ERROR),("name","unlisted")]:
        trial("paper_"+k,dict(template,**{k:v}))
    trial("other_enabled",other={"name":"alpaca-trading","enabled":True})
    trial("renamed_other",other={"name":"different","enabled":False})
    for k,v in [("url","invalid"),("type","invalid"),("unexpected",True)]:
        trial("transport_"+k,dict(template,transport=dict(template["transport"],**{k:v})))
    return record


def contents(k):
    if k==CLOCK:return {"is_open":True,"timestamp":TIME}
    if k==QUOTE:return {"quotes":{"TEST":{"ap":10,"bp":9.99,"as":2,"bs":3,"t":TIME,"c":["R"],"ax":"V","bx":"V"}}}
    if k==NEWS:return {"news":[{"id":7,"source":"benzinga","created_at":TIME,"updated_at":TIME,"symbols":["TEST"]}]}
    if k==MOVERS:return {"last_updated":TIME,"gainers":[{"symbol":"TEST","price":10,"percent_change":2}],
                          "losers":[{"symbol":"DEMO","price":4,"percent_change":-1}]}
    raise AssertionError("unknown invented response")


def wrapper(k):
    return {"_alpaca_mcp_security":{"tool_name":k},"data":contents(k)}


def text(part):
    return {"type":"text","text":encode(part) if type(part) is not str else part}


def mock_read(env,k,tools,response,calls):
    def call(method,params):
        require(method=="mcpServer/tool/call" and params["server"]==MARKET and params["tool"]==k)
        require(k in (CLOCK,NEWS,QUOTE,MOVERS))
        calls.append(k)
        return response
    d=env["read"](call,"TEST",tools,k,{})
    if k==QUOTE:return env["quote_fields"](d,("TEST",))
    if k==NEWS:return env["news_fields"](d)
    if k==MOVERS:return env["movers"](d)
    return {key:d[key] for key in ("timestamp","is_open")}


def inventories(env):
    tools={k:desc(k) for k in sorted(env["ALLOWED"])}
    item={"name":MARKET,"authStatus":"oAuth","tools":tools}
    record={}
    def one(label,response):
        def listed(method,args):
            require(method=="mcpServerStatus/list" and args["serverName"]==MARKET and args["threadId"]=="TEST")
            return deepcopy(response)
        status,found=outcome(lambda:env["inventory"](listed,"TEST"))
        trace=[]
        after="unreached"
        if status==CLEAN:
            clean={"structuredContent":wrapper(CLOCK)}
            after=outcome(lambda:mock_read(env,CLOCK,found,clean,trace))[0]
        record[label]=dict(inventory=status,read=after,handoff=trace)
    one("clean_mapping",{"data":[item]})
    one("clean_list",{"data":[dict(item,tools=list(tools.values()))]})
    one("empty",{"data":[]})
    one("wrong_auth",{"data":[dict(item,authStatus="unknown")]})
    one("wrong_name",{"data":[dict(item,name="unlisted")]})
    one("server_repeated",{"data":[item,item]})
    one("outer_error",{"data":[item],"error":ERROR})
    one("inner_error",{"data":[dict(item,error=ERROR)]})
    one("mapping_instead_of_server_list",{"data":{MARKET:item}})
    def tool(label,new):
        one(label,{"data":[dict(item,tools=new)]})
    tool("missing_key",{k:v for k,v in tools.items() if k!=NEWS})
    tool("extra_key",dict(tools,extra=desc("extra")))
    tool("list_duplicate",list(tools.values())+[tools[CLOCK]])
    tool("list_member_scalar",list(tools.values())[:-1]+["unlisted"])
    tool("list_member_embedded_error",[dict(v,error=ERROR) if v["name"]==CLOCK else v for v in tools.values()])
    tool("bad_sibling",dict(tools,**{NEWS:False}))
    for label,representation in [
         ("different_listed_name",desc(NEWS)),("different_unlisted_name",desc("unlisted")),
         ("missing_name",{"inputSchema":tools[CLOCK]["inputSchema"]}),("null_name",desc(None)),
         ("blank_name",desc("")),("missing_schema",{"name":CLOCK}),("null_descriptor",None),
         ("empty_schema",dict(desc(CLOCK),inputSchema={})),
         ("wrong_descriptor_type","invalid"),("error_in_description",dict(desc(CLOCK),error=ERROR)),
         ("schema_list",dict(desc(CLOCK),inputSchema=[])),
         ("requires_unprovided",dict(desc(CLOCK),inputSchema={"required":["x"],"properties":{"x":{}}}))]:
        tool(label,dict(tools,**{CLOCK:representation}))
    return record


def responses(env):
    tools={k:desc(k) for k in sorted(env["ALLOWED"])}
    states={}
    expected={}
    def add(k,name,response):
        trace=[]
        status,projection=outcome(lambda:mock_read(env,k,tools,response,trace))
        require(len(trace)<=1)
        if status==CLEAN:
            if k not in expected:
                require(name=="clean_structured")
                expected[k]=projection
            status="same_projection" if projection==expected[k] else "altered_projection"
        states[k+"/"+name]=status
    for k in (CLOCK,QUOTE,NEWS,MOVERS):
        clean=wrapper(k)
        add(k,"clean_structured",{"structuredContent":clean})
        add(k,"clean_text",{"content":[text(clean)]})
        add(k,"clean_mirrored",{"isError":False,"structuredContent":clean,"content":[text(clean)]})
        add(k,"content_error_instead",{"content":[text({"error":ERROR})]})
        add(k,"wrong_tool",{"structuredContent":dict(clean,_alpaca_mcp_security={"tool_name":"unlisted"})})
        add(k,"structured_and_error_text",{"structuredContent":clean,"content":[text({"error":ERROR})]})
        add(k,"structured_and_unparseable_text",{"structuredContent":clean,"content":[text("Unrecognized reply")]})
        add(k,"structured_and_wrong_tool_text",{"structuredContent":clean,"content":[text(wrapper(NEWS if k!=NEWS else QUOTE))]})
        add(k,"structured_and_nontext_error",{"structuredContent":clean,"content":[{"type":"other","error":ERROR}]})
        add(k,"error_as_metadata",{"structuredContent":clean,"_meta":{"errors":[ERROR]}})
        add(k,"duplicate_raw_keys",{"content":[text('{"data":{},'+encode(clean)[1:])]})
        for where in ("outer","envelope","data","security","nested"):
            for key in ("error","errors","code","message","isError","is_error"):
                packet={"structuredContent":deepcopy(clean)}
                inner=packet["structuredContent"]
                slots={"outer":packet,"envelope":inner,"data":inner["data"],"security":inner["_alpaca_mcp_security"]}
                if where=="nested":
                    inner["data"]["provider"]={"detail":[{"error":ERROR}]}
                    add(k,"data_nested_error",packet)
                    break
                slots[where][key]=True if key in ("isError","is_error") else ERROR
                add(k,where+"_"+key,packet)
        if k==CLOCK:continue
        def target(d):
            if k==NEWS:return d["news"][0]
            if k==QUOTE:return d["quotes"]["TEST"]
            return d["gainers"][0]
        for key in ("error","errors","code","message","isError","is_error","Error","provider","row_meta"):
            changed=deepcopy(clean)
            value=True if key in ("isError","is_error") else ERROR
            if key=="provider":value={"error":ERROR}
            if key=="row_meta":value=[{"errors":[ERROR]}]
            target(changed["data"])[key]=value
            add(k,"row_"+key,{"structuredContent":changed})
        changed=deepcopy(clean)
        if k==MOVERS:
            changed["data"]["losers"][0]["error"]=ERROR
            add(k,"second_side_error",{"structuredContent":changed})
        if k==NEWS:
            target(changed["data"])["headline"]="A typographic error was corrected"
            add(k,"ordinary_mention",{"structuredContent":changed})
        changed=deepcopy(clean)
        if k==QUOTE: changed["data"]["quotes"]["TEST"]=None
        if k==NEWS: changed["data"]["news"][0]=None
        if k==MOVERS: changed["data"]["gainers"][0]=None
        add(k,"null_row",{"structuredContent":changed})
    return states


def run(env):
    config=validate_settings(env)
    discovery=inventories(env)
    packets=responses(env)
    require(config["clean"]==config["enabled_reversed"]==CLEAN)
    for name in ("clean_mapping","clean_list"):
        require(discovery[name]=={"inventory":CLEAN,"read":CLEAN,"handoff":[CLOCK]})
    require(all(v=="same_projection" for key,v in packets.items() if "/clean_" in key))
    require(all(v["handoff"] in ([],[CLOCK]) for v in discovery.values()))
    return dict(config=config,inventory=discovery,packets=packets,
                counts=dict(config=dict(Counter(config.values())),
                   inventory=dict(Counter(r["inventory"] for r in discovery.values())),
                   packets=dict(Counter(packets.values()))),
                client_launched=False,real_settings_read=False,requests_sent=0,actual_authority=None)
