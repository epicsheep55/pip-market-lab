"""In-memory counterexamples. No comparator study is launched, no market prices are retrieved."""
from copy import deepcopy
from decimal import Decimal as D


def run(a,v,original_jobs):
    need=a["need"]
    rejected=[]
    def fails(name,fn,*args):
        try: fn(*args)
        except ValueError: rejected.append(name)
        else: raise ValueError("missing disproof "+name)
    timing=a["own"]("controls/timing.py")["tests"]()
    c=a["own"]("critic/paper.py")
    accounts=c["tests"]()
    screen=a["own"]("screen_bounds.py")["audit"]
    roster=a["route"]
    for i,(path,program) in enumerate([
         ("./pulse33/operator/Ten.json","ten.py"),("Nine.json","ten.py"),
         ("Ten.json","markets.py"),("Ten.json","operator/paper/simulate.py"),
         ("pulse33/operator/../operator/Ten.json","ten.py"),
         ("Other.json",None),("Ten.json","../ten.py")]):
        fails("restriction_"+str(i),roster,path,program)
    need(roster("pulse33/operator/Ten.json","pulse33/operator/ten.py")=="ten","ten route")
    need(roster("Nine.json",None)=="nine","nine route")
    # Simulated extra worker on the same timing geometry. No fake operator file is written.
    j=v["parse"](a["read"](a["OP"]/"Nine.json",a["PINS"]["Nine.json"]))
    j.update(suite="ten",operator_sha256=a["PINS"]["ten.py"],worker_count=10)
    last=dict(j["jobs"][0],name="usquote",folder="operator/paper",pid=max(t["pid"] for t in j["jobs"])+1,
              code_sha256=a["PINS"]["paper/simulate.py"])
    j["jobs"].append(last)
    j["start"]=j["start"].replace("T17:","T18:")
    j["end"]=j["end"].replace("T17:","T18:")
    for row in j["jobs"]:
        for field in ("began_utc","finished_utc"):row[field]=row[field].replace("T17:","T18:")

    def shape(packet):
        return a["shape"](v,"ten",packet,original_jobs)
    code=a["read"](a["OP"]/"paper/simulate.py",a["PINS"]["paper/simulate.py"])
    def bind(packet):
        raw=v["canonical"](packet)+b"\n"
        last["reference_sha256"]=a["digest"](raw)
        last["normalized_result_sha256"]=a["digest"](raw[:-1])
        checked,_=v["match"](last,code,raw)
        return checked
    d=c["_fiction"](empty=True)
    d.update(entry="2026-12-30T17:38:01.000000000Z",exit="2026-12-30T17:53:01.000000000Z",
             duration_ns=900*10**9,exit_counts={"missing":21})
    empty=bind(d)
    need(c["proof"](empty)["blocked"]==12 and screen(empty,j["start"])["passed_exit_count"]==0,"missing stocks")
    need(shape(j)["independent"]["peak"]==10,"synthetic tenth tie")
    for index,field,value in [(-1,"name","operator"),(-1,"folder","operator"),
            (-1,"folder","operator/other"),(-1,"folder","operator/../operator/paper"),
            (-1,"code_sha256","0"*64),(-1,"orders",False),(-1,"reference_equal",1),
            (5,"folder","operator/paper"),(5,"reference_sha256","0"*64),
            (2,"normalized_result_sha256","0"*64),(7,"code_sha256","0"*64)]:
        changed=deepcopy(j)
        changed["jobs"][index][field]=value
        fails("job_"+str(len(rejected))+"_"+field,shape,changed)
    fails("tenth_absent",shape,dict(j,jobs=j["jobs"][:-1]))
    fails("out_of_order",shape,dict(j,jobs=list(reversed(j["jobs"]))))
    fails("new_unregistered_operator",shape,dict(j,jobs=j["jobs"]+[last]))
    fails("controller_swap",shape,dict(j,operator_sha256=a["PINS"]["markets.py"]))
    fails("raw_mismatch",v["match"],last,code,v["canonical"](d))
    fails("code_mismatch",v["match"],last,code+b"\n",v["canonical"](d)+b"\n")
    # Nominal $10 synthetic ask, entry bid 9.99, later 10.02 / 10.03.
    # A roster symbol is used solely as an invented parser test.
    test=c["_fiction"]()
    test.update(entry=d["entry"],exit=d["exit"],duration_ns=d["duration_ns"],
                picks={"all":"AMD","tagged":"AMD"},exit_counts={"passes screen":1,
                "missing":17,"instrument under review":3},exit_passed=["AMD"])
    money=lambda x:format(x,".6f")
    for r in test["rows"]:
        r["symbol"]="AMD"
        if r["case"]=="capped":continue
        bps=D(r["per_side_bps"])/10000
        qty=D(r["modeled_shares"])
        proceeds=D("10.02")*qty*(1-bps)
        fees=D("20.02")*qty*bps
        end=D(r["estimated_cash"])+proceeds
        r.update(entry_mid="9.995",bid="10.02",fees=money(fees),sale_credit=money(proceeds),
                 crossing=money(D(".01")*qty),midpoint_change=money(D(".03")*qty),
                 before_fees=money(D(".02")*qty),end=money(end),net=money(end-D(r["start"])),
                 without_single_winner=money(min(D(r["start"]),end)))
    template=bind(test)
    book=c["proof"](template)
    need(book["blocked"]==4 and book["round_trips"]==8 and book["same_exposure"] is True and
         book["distinct_paper_sale_symbols"]==1,"shared symbol is one exposure")
    screen(template,j["start"])
    def bad(label,**kwargs):
        fails(label,screen,dict(test,**kwargs),j["start"])
    bad("missing_name",exit_counts={"missing":19,"passes screen":1})
    bad("nonpositive_reason",exit_counts={"passes screen":1,"missing":20,"time":0})
    bad("unknown_reason",exit_counts={"passes screen":1,"other":20})
    bad("wrong_count",exit_passed=[])
    bad("double_name",exit_passed=["AMD","AMD"],exit_counts={"passes screen":2,"missing":19})
    bad("under_review",exit_passed=["VNQ"])
    bad("blocked_pick",picks={"all":"VNQ","tagged":None})
    bad("impossible_tag",picks={"all":None,"tagged":"AMD"})
    bad("sale_missing",exit_passed=[],exit_counts={"missing":21})
    bad("first_closed",entry="2026-12-30T17:40:00.000000000Z",duration_ns=781*10**9)
    bad("last_closed",exit="2026-12-30T17:55:00.000000000Z",duration_ns=1019*10**9)
    bad("collision",selection_sha256=test["exit_sha256"])
    fails("replay_before_exit",screen,test,"2026-12-30T17:53:00.999999999Z")
    for key,value in [("entry_mid","9.90"),("crossing","10.000000"),("modeled_shares","10.122")]:
        altered=deepcopy(test)
        altered["rows"][4][key]=value
        fails("inconsistent_"+key,screen,altered,j["start"])
    need(len(set(rejected))==len(rejected),"duplicated disproofs")
    return dict(controls=timing,critic=accounts,lead_negative=rejected,lead_rejections=len(rejected),
                synthetic_cases=["all entries blocked","one fictional exposure repeated across eight sale rows"],
                synthetic_only=True,actual_market_inputs=False)
