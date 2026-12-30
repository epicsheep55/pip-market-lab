"""Research-only extraction with pinned annual inputs and no brokerage functions."""
import csv, hashlib, io, json, sys
from datetime import date, datetime, timezone
from decimal import Decimal as D, localcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from annual_signal import Annual, Filing, FIELDS, require

DATA = ("nvidia/Facts.json","alphabet/Facts.json")
CODE = ("Plan.md", "annual_signal.py", "test_signal.py", "report.py")
PINNED = DATA + CODE
OUTPUTS = ("Checks.csv","Scale.json")
def sha(b):
    return hashlib.sha256(b).hexdigest()
def enc(o):
    return (json.dumps(o,indent=2,sort_keys=True,allow_nan=False)+"\n").encode("ascii")
def read(p):
    f = HERE/p
    require(f.resolve()==f and f.is_file() and f.is_relative_to(HERE),p)
    return f.read_bytes()
def save(p,b):
    f=HERE/p
    require(f.resolve()==f and f.is_relative_to(HERE),p)
    with f.open("xb") as out:out.write(b)
    require(read(p)==b,p)
    return sha(b)
def load(p):
    def clean(items):
        require(len(items)==len(dict(items)),"duplicate key")
        return dict(items)
    return json.loads(read(p),object_pairs_hook=clean,parse_constant=lambda x:require(False,"invalid"))
def digests(names):
    return {f:sha(read(f)) for f in names}
def parse_rows():
    for source,ticker,baseline,folder in zip(DATA,("NVDA","GOOGL"),(2023,2022),("1045810","1652044")):
        data=load(source)
        nv=ticker=="NVDA"
        require((data["ticker"] if nv else data["listing"])==ticker,"ticker")
        rows=data["years"]
        require([r["year"] for r in rows]==list(range(baseline,baseline+4)),"missing fiscal year")
        if nv:
            require(len(data["as_filed_pairs"])==3 and data["split"]["factor"]==10,"NVDA shares")
        else:
            require(tuple(data["prior_column_fields"])==FIELDS[1:],"Alphabet fields")
        for i,(last,now) in enumerate(zip(rows,rows[1:])):
            year=now["year"]
            require(now["source"].startswith("https://www.sec.gov/Archives/edgar/data/"+folder+"/"),"source")
            require(last["filed"]<now["filed"] and last["end"]<now["end"],"time")
            require(now["released"]<=now["filed"],"availability")
            if nv:
                orig=data["as_filed_pairs"][i]
                factor=orig["common_basis_factor"]
                require(factor==(10 if year==2024 else 1) and orig["year"]==year and orig["source"]==now["source"],"split date")
                current,prior=Annual.read(orig["current"]),Annual.read(orig["previous"])
                for co,ref in [(current,now),(prior,last)]:
                    for name in FIELDS:
                        m=factor if name=="diluted_shares" else 1
                        require(m*getattr(co,name)==ref[name],"split-adjusted agreement")
                require(current.diluted_shares==now["diluted_shares_as_filed"],"initial denominator")
                conc=now["data_center"]
                dependency="Data Center"
                direct=now["direct_customer_revenue_pct_10plus"]
            else:
                factor=1
                current=Annual.read(now)
                old=data["as_filed_previous_year_by_10k"][str(year)]
                prior=Annual(year-1,*old)
                require(prior==Annual.read(last),"comparative column changed")
                for r in (last,now):
                    require(r["diluted_class_a_as_converted"]+r["diluted_class_c"]==r["diluted_shares"],"share classes")
                conc=now["ads"]
                dependency="Google advertising"
                direct=[]
            filing=Filing(ticker,date.fromisoformat(now["end"]),date.fromisoformat(now["filed"]),current,prior)
            yield filing,factor,dependency,conc,direct,now["source"]

def fmt(x):
    return f"{x:.8f}"
def grow(x,y):
    require(y>0,"positive growth base")
    return fmt(D(100)*(x-y)/y)

def compute():
    records=[]
    for f,factor,demand,conc,direct,source in parse_rows():
        a,b=f.now,f.before
        t=f.tests()
        records.append(dict(ticker=f.ticker,year=a.year,end=f.end.isoformat(),filed=f.filed.isoformat(),
            revenue=a.revenue,revenue_yoy_pct=grow(a.revenue,b.revenue),operating_income=a.operating_income,
            operating_margin_pct=fmt(D(100)*a.operating_income/a.revenue),
            prior_operating_margin_pct=fmt(D(100)*b.operating_income/b.revenue),
            margin_change_bp=fmt(D(10000)*(D(a.operating_income)/a.revenue-D(b.operating_income)/b.revenue)),
            earnings=a.net_income,earnings_yoy_pct=grow(a.net_income,b.net_income),
            net_margin_pct=fmt(D(100)*a.net_income/a.revenue),
            cfo=a.cfo,cfo_yoy_pct=grow(a.cfo,b.cfo),capex=a.capex,capex_yoy_pct=grow(a.capex,b.capex),
            capex_to_cfo_pct=fmt(D(100)*a.capex/a.cfo),cash_proxy=a.cash,cash_yoy_pct=grow(a.cash,b.cash),
            cash_margin_pct=fmt(D(100)*a.cash/a.revenue),cash_normalized_change_pct=grow(a.cash*b.diluted_shares,b.cash*a.diluted_shares),
            sbc=a.sbc,sbc_to_revenue_pct=fmt(D(100)*a.sbc/a.revenue),
            shares_as_filed=a.diluted_shares,normalized_shares=a.diluted_shares*factor,
            shares_yoy_pct=grow(a.diluted_shares,b.diluted_shares),
            dependency=demand,dependency_sales=conc,dependency_sales_pct=fmt(D(100)*conc/a.revenue),
            direct_customer_shares_pct="|".join(map(str,direct)),
            revenue_gate=int(t["revenue"]),margin_gate=int(t["margin"]),cash_gate=int(t["cash"]),
            annual_gate=int(all(t.values())),original_price=str(f.boundary(1)),
            normalized_price=str(f.boundary(factor)),price_checked=0,
            status="UNPRICED" if all(t.values()) else "BUSINESS_MISS",source=source))
    require(len(records)==6,"pair count")
    stream=io.StringIO(newline="")
    writer=csv.DictWriter(stream,fieldnames=list(records[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    start=D("40000")
    goal=D("4000")*12
    markets=[]
    for count,size in [(1,D("1")),(1,D(".0775")),(2,D(".0775"))]:
        deployed=start*size*count
        markets.append({"count":count,"each_used_pct":str(size*100),"capital_deployed":str(deployed),
                     "net_return_on_deployed_pct":fmt(goal*100/deployed),
                     "gain_if_doubled_net":str(deployed),
                     "shortfall_if_doubled_net":str(goal-deployed)})
    price_drop=(D("1.20")*D(30)/D(50)-1)*100
    scale=enc(dict(start=str(start),goal=str(goal),required_end=str(start+goal),
        equal_monthly_rate_if_reinvested_pct=fmt(D(100)*(((start+goal)/start)**(D(1)/12)-1)),
        assumption="Single deployment for one year. Other cash earns zero. No withdrawals. Returns net of costs. Illustration only.",
        illustration=markets,
        cash_per_share_increase_pct=20,opening_multiple=50,closing_multiple=30,
        hypothetical_price_change_pct_excluding_distributions_and_costs=fmt(price_drop)))
    return {"Checks.csv":stream.getvalue().encode("ascii"),"Scale.json":scale}

def main():
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
            and sys.version_info[:2]==(3,12),"Python -B -I -S 3.12")
    args=sys.argv[1:]
    if args==["freeze"]:
        require(not any((HERE/p).exists()for p in OUTPUTS),"outputs present")
        pin=save("Inputs.json",enc(dict(time=datetime.now(timezone.utc).isoformat(),files=digests(PINNED),
                        scope="Accounting and algebra only. Input figures already seen.")))
        print("sealed",pin)
        return
    require(len(args)==2 and args[0] in ("score","check"),"explicit command required")
    require(sha(read("Inputs.json"))==args[1] and load("Inputs.json")["files"]==digests(PINNED),"input drift")
    with localcontext() as ctx:
        ctx.prec=60
        outputs=compute()
    require(tuple(outputs)==OUTPUTS,"unexpected output")
    if args[0]=="score":
        for n,b in outputs.items():save(n,b)
    for n,b in outputs.items():require(read(n)==b,"result drift")
    print(enc(digests(OUTPUTS)).decode(),end="")
if __name__=="__main__":main()
