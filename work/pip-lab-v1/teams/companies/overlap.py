"""Build or verify a read-only concentration illustration for September 30, 2025."""
from decimal import Decimal as D, ROUND_DOWN, ROUND_HALF_UP, localcontext
import html,hashlib,base64,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from report import HERE,read,load,save,enc,sha,require

AUDIT = "352152e2737b7af3a3d097e05c116516a48b6449fc78b1bd384515a3deb0686a"
LIMITS = "043885ef05642af8272ee0c7ce59963d5cd3d7ed89f4a7cac5dc4278f38fc0cf"
CENT = D(".01")
BOOK = D(40000)
FUND = D(680289277221)
MV = {"NVDA":54283672893, "GOOGL":16861146159, "GOOG":13560859129}
QTY = {"NVDA":290940470, "GOOGL":69358890, "GOOG":55679980}
ASOF="2025-09-30"
CASE = {"A":(40000,0,0),"B":(32000,4000,0),"C":(32000,3100,1800)}
FONT = HERE.parents[1]/"combined_scan/rev2/scratch/dashboard/web"

def money(x):
    return str(x.quantize(CENT,rounding=ROUND_HALF_UP))
def item(x):
    return {"usd":money(x),"pct":money(100*x/BOOK),"exact":f"{x:.12f}"}
def portfolio(spy,each,idle):
    require(all(type(x)is int and x>=0 for x in (spy,each,idle)) and spy+2*each+idle==BOOK,"one budget")
    direct={"NVDA":D(each),"GOOGL":D(each),"GOOG":D(0)}
    indirect={s:D(spy*mv)/FUND for s,mv in MV.items()}
    values={s:indirect[s]+direct[s] for s in MV}
    values["Alphabet"]=values["GOOG"]+values["GOOGL"]
    values["combined"]=values["NVDA"]+values["Alphabet"]
    values["cash"]=D(idle)
    values["other_SPY_net_assets"]=spy-sum(indirect.values())
    values["loss_magnitude"]=values["combined"]*D(".30")
    values["stressed_final"]=BOOK-values["loss_magnitude"]
    require(abs(values["combined"]+values["other_SPY_net_assets"]+idle-BOOK)<D("1e-36"),"conservation")
    allocation={"SPY":spy,"NVDA":each,"GOOGL":each,"cash":idle}
    stress={}
    for drop in range(0,51,5):
        lost=values["combined"]*drop/100
        stress[str(drop)]={"loss":money(lost),"left":money(BOOK-lost),"decline":money(lost*100/BOOK)}
    return dict(allocation=allocation,indirect=money(sum(indirect.values())),
                nvidia_hidden=money(indirect["NVDA"]),alphabet_hidden=money(indirect["GOOG"]+indirect["GOOGL"]),
                combined_direct=money(sum(direct.values())),balances={k:item(v) for k,v in values.items()},stress=stress)

def reference():
    require(sha(read("critic/Holdings.json"))==AUDIT and sha(read("critic/Room.json"))==LIMITS,"external pins")
    peer=load("critic/Holdings.json")
    room=load("critic/Room.json")
    require(peer["as_of"]==ASOF and peer["net_assets_USD"]==FUND and peer["reference_share_counts"]==QTY
            and peer["schedule_market_values_USD"]==MV,"independent facts")
    scenarios={}
    for k,params in CASE.items():
        own=portfolio(*params)
        their=peer["scenarios"][k]
        require(own["allocation"]==their["allocations"],"weights")
        for name,v in own["balances"].items():
            ours=their["outcomes"][name]
            require(v["usd"]==ours["rounded_USD"] and v["pct"]==ours["rounded_pct"],"rounded amounts")
            require(abs(D(v["exact"])-D(ours["USD"]))<=D("0.00000000051"),"exact dollars")
        require(own["stress"]["30"]["loss"]==their["outcomes"]["loss_magnitude"]["rounded_USD"],"loss")
        scenarios[k]=own
    extra={}
    for name,mv in (("NVIDIA",MV["NVDA"]),("Alphabet",MV["GOOGL"]+MV["GOOG"])):
        amt=(BOOK/10-D(32000*mv)/FUND).quantize(CENT,rounding=ROUND_DOWN)
        require(amt*100==room["hypothetical_cent_room"][name]["room_cents"],"one-company limit")
        extra[name]=str(amt)
    return {"as_of":ASOF,"net_assets":int(FUND),"values":MV,"shares":QTY,
            "scenarios":scenarios,"single_company_limit_room":extra,
            "checks":{"peer_holdings":AUDIT,"peer_limits":LIMITS}}
def b64(b):
    return base64.b64encode(b).decode("ascii")
def build(data):
    script="\n'use strict'\nconst snapshot="+enc(data).decode().strip()+";\n"+read("overlap.js").decode("utf8").replace("\r\n","\n")+"\n"
    require("</script" not in script.lower(),"script payload")
    replacements={"CSS":read("overlap.css").decode(),"SCRIPT":script,
                  "CSP":b64(hashlib.sha256(script.encode()).digest()),
                  "FONT":b64((FONT/"manrope.woff2").read_bytes()),
                  "LICENSE":html.escape((FONT/"manrope-LICENSE.txt").read_text(encoding="utf8"))}
    template=read("overlap.src").decode()
    for tag,body in replacements.items():
        key="@@"+tag+"@@"
        require(template.count(key)==1,tag)
        template=template.replace(key,body)
    require("@@" not in template,"tag")
    return template.replace("\r\n","\n").encode()

def main():
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
            and sys.version_info[:2]==(3,12),"Python 3.12 -B -I -S required")
    args=sys.argv[1:]
    require(args in (["preview"],["check"]) or len(args)==2 and args[0]=="release","mode")
    with localcontext() as ctx:
        ctx.prec=60
        data=reference()
        out=build(data)
    digest=sha(out)
    name="View-"+digest[:12]+".html"
    for fn,blob in (("Overlap.json",enc(data)),(name,out)):
        if args==["preview"] and not (HERE/fn).exists():save(fn,blob)
        require(read(fn)==blob,"stage")
    if args[0]=="release":
        require(args[1]==digest,"unverified preview")
        save("Overlap.html",out)
    if args[0]!="preview":require(read("Overlap.html")==out,"release")
    print(name,digest,sha(enc(data)))
if __name__=="__main__":main()
